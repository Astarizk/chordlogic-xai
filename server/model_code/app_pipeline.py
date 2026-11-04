"""The app's answer pipeline with a music-theory guardrail (added 2026-10-16; NOT IN PAPER - an inference method, no
training value changes), and its test on the 500 app questions of the MF-Skills test split.

Why: asked in one step ("give me a progression in C minor and explain it"), the retrained Stage 2 often wrote a
broken progression (one chord 24 times; greedy decoding falls into a loop, and 24 is a common length of the Stage 1
generation examples, which share the task name), and the explanation written over it then named chords that were not
in it or mislabelled guitar shapes: 35% of those explanations had a wrong claim. With 4 or more different chords, 0%
had one. Explaining a GIVEN progression whose facts are in the question is 97.2% error-free (explanation_eval.py).

The pipeline (one app answer):
  1. Progression. The program writes the JSON answer up to "progression": (task, key, genre, from the question); the
     model writes the chord list (the paper's interactive decoding: temperature 0.6, top_p 0.9, seeded). The program
     accepts it only if it has 3-8 chords, at least 3 different ones, all readable and all in the key (the same rules
     as the training JSON examples). Otherwise the model tries again (MAX_TRIES in total); after that the program
     uses a common beginner progression of the key (I-V-vi-IV in major, i-VI-III-VII in minor).
  2. Explanation. The program computes the facts for that progression (theory_facts.add_facts) and asks the model
     "What job does each chord do in this progression?" - the question type the model explains 97% correctly.
  3. Guardrail. theory_facts.check() reads every claim of the explanation. A wrong claim -> the model tries again;
     after MAX_TRIES the program writes the explanation from the rule engine itself (fallback_explanation(), correct by
     construction). The app shows the JSON answer of paper l.469: task, key, genre, progression, explanation, difficulty.

    python app_pipeline.py --adapter stage2 --spot-check     # the test: eval/app_pipeline_stage2.json + a sheet
    python app_pipeline.py --adapter stage2 --split validation   # (v2) the development measure, on validation
    python app_pipeline.py --fake gold --limit 32            # no model: the training answers (tests the code)
    python app_pipeline.py --fake broken --limit 32          # no model: always-broken answers (every fallback runs)

v2 (2026-10-17): the paper's validation layer joins the rule-engine checker: Music21 parses every chord and checks the
beginner diatonic profile and every Roman numeral an explanation claims (music21_guard.py); every chord must be in the
guitar chord dictionary with fret coordinates (guitar_chords.py); the final answer is validated by a Pydantic model
(app_schema.py) and carries the Roman-numeral analysis, the chord shapes, status (ok / safe_default), retry_count and
a validation report. The result reports the paper's metrics: theoretical compliance rate (the model's first
progression and first explanation pass every check), guardrail intervention rate, Safe Default rate. Needs music21
and pydantic (requirements-app.txt).

Options: --limit N, --batch-size N, --out FILE. Every 16 questions are saved at once; a stop for today is checked
between them and the next run continues after the last saved group (same seeds, so the same answers).
"""

# =====================================================================================================
# PLAIN-ENGLISH GUIDE - how the app makes one answer
# -----------------------------------------------------------------------------------------------------
#   app_question()           the question the app sends for a key (with the key's chords as facts)
#   progression_prefix()     the JSON the program writes before the chords
#   read_progression() / check_progression()   the model's chord list, and why it is not accepted (or None)
#   fallback_progression()   the key's I-V-vi-IV (major) or i-VI-III-VII (minor)
#   explanation_question()   "What job does each chord do in this progression?" + the progression's facts
#   fallback_explanation()   an explanation written from the facts by the program
#   answer_questions()       steps 1-3 for a group of questions (the model is passed in as two functions)
# =====================================================================================================

import argparse
import collections
import json
import os
import random
import re
import sys
import time

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

import config
import guitar_chords as gc
import music21_guard as m21g
import theory_facts as tf
from app_schema import schema_errors
from next_chord_eval import (EVAL_DIR, PAUSED_EXIT_CODE, adapter_fingerprint, adapter_folder, generate_answers,
                             load_partial, stop_requested)

# 2026-10-17 (v2): the paper's validation layer - Music21 (chord parsing, beginner diatonic profile, Roman numerals),
# the allowed guitar chord dictionary, the Pydantic schema and status=safe_default - on top of the rule-engine checker.
GUARD_VERSION = "v2: rule engine + Music21 + chord dictionary + Pydantic"

MAX_TRIES = 3
PROG_MIN, PROG_MAX, MIN_DISTINCT = 3, 8, 3  # the training JSON examples: 3-8 chords, 3-6 different, all in the key
PROG_MAX_NEW_TOKENS = 64                   # 8 chords take at most ~40 tokens; a 24-chord loop is cut and rejected
EXPLAIN_INSTRUCTION = "What job does each chord do in this progression?"  # the most common "function" question
FALLBACK_NUMERALS = {"major": ("I", "V", "vi", "IV"), "minor": ("i", "VI", "III", "VII")}
APP_FIELDS = ("task", "key", "genre", "progression", "explanation", "difficulty")  # paper l.469
GROUP = 16


# ---- the questions and the program's parts ---------------------------------------------------------

def app_question(key, instruction):
    """The question the app sends: the request and the key, with the key's chords as facts (as in training)."""
    return {"instruction": instruction, "input": tf.add_facts(f"key: {key}; difficulty: beginner"), "output": ""}


def progression_prefix(key):
    """The JSON answer up to "progression": - it ends on a token boundary of the training answers (checked on all
    500 test answers: the next token is ' ["')."""
    return json.dumps({"task": "progression_generation", "key": key, "genre": "unspecified"})[:-1] + ', "progression":'


def read_progression(generated):
    """The chord list the model wrote after the prefix (up to the first ]), or None if it is not a list of names."""
    if "]" not in generated:
        return None
    try:
        value = json.loads(generated.split("]", 1)[0].strip() + "]")
    except json.JSONDecodeError:
        return None
    if isinstance(value, list) and value and all(isinstance(c, str) and c.strip() for c in value):
        return [c.strip() for c in value]
    return None


def check_progression(prog, key):
    """None if the progression is accepted, else the reason it is not."""
    if prog is None:
        return "no readable chord list"
    if not PROG_MIN <= len(prog) <= PROG_MAX:
        return f"not {PROG_MIN}-{PROG_MAX} chords"
    if not all(tf.CHORD_PARTS_RE.match(c) for c in prog):
        return "a chord name that cannot be read"
    if not all(tf.in_key(c, key) for c in prog):
        return "a chord outside the key"
    if len(set(prog)) < MIN_DISTINCT:
        return f"fewer than {MIN_DISTINCT} different chords"
    problems = m21g.check_progression(prog, key)  # v2: Music21 parse + beginner profile, the chord dictionary
    if problems:
        return {"chord_parse": "Music21 cannot parse a chord", "allowed_dictionary": "a chord not in the guitar dictionary",
                "beginner_diatonic": "Music21: a chord outside the key"}[problems[0]["check"]]
    return None


def fallback_progression(key):
    names = {tf.chord_numeral(c, key): c for c in tf.key_chord_names(key, tf.KEY_CHORDS)}
    return [names[n] for n in FALLBACK_NUMERALS[key.split()[1]]]


def explanation_question(key, prog):
    return {"instruction": EXPLAIN_INSTRUCTION, "input": tf.add_facts(f"key: {key}; progression: {' - '.join(prog)}"),
            "output": ""}


def _join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def fallback_explanation(key, prog):
    """An explanation written by the program from the rule engine's facts (used when the model's explanations keep
    failing the check): one sentence per chord, then the guitar shapes."""
    chords = list(dict.fromkeys(prog))
    parts = [f"In {key}, here is what each chord does."]
    for c in chords:
        num, _, job, group, _ = tf.role(c, key)
        parts.append(f"{c} is {num}: {job}." if group != "outside"
                     else f"{c} is {num}, from outside the key: {tf.strip_outside(job)}.")
    plain = [c for c in chords if "/" not in c]
    opens = [c for c in plain if c in tf.OPEN_SHAPES]
    barres = [c for c in plain if c not in tf.OPEN_SHAPES]
    o = (f"{_join(opens)} uses an open shape" if len(opens) == 1 else f"{_join(opens)} use open shapes") if opens else ""
    b = (f"{_join(barres)} is usually a barre chord" if len(barres) == 1
         else f"{_join(barres)} are usually barre chords") if barres else ""
    if o or b:
        parts.append("On guitar, " + (f"{o}, while {b}." if o and b else f"{o or b}."))
    return " ".join(parts)


def explanation_problems(text, question_input, key):
    """Every problem the guardrail finds in an explanation: the rule-engine checker (theory_facts.check: numerals,
    invented chords, in/outside the key, chord jobs, guitar shapes) and Music21's check of the numerals (v2)."""
    return tf.check(text, question_input) + m21g.check_explanation(text, key)


def app_answer(key, prog, explanation, status="ok", retry_count=0, report=None):
    """The JSON answer the app shows: the paper's six fields (l.469) and the fields the program adds."""
    return json.dumps({"task": "progression_generation", "key": key, "genre": "unspecified", "progression": prog,
                       "explanation": explanation, "difficulty": "beginner",
                       "roman_numerals": m21g.roman_numerals(prog, key),
                       "chord_shapes": {c: gc.shape(c) for c in dict.fromkeys(prog)},
                       "status": status, "retry_count": retry_count, "validation_report": report or {}},
                      ensure_ascii=False)


# ---- steps 1-3 for a group of questions --------------------------------------------------------------

def answer_questions(items, write_progressions, write_explanations, max_tries=MAX_TRIES):
    """items: [{"key", "question"}]. write_progressions(questions, prefixes, attempt) and
    write_explanations(questions, attempt) return the model's texts (the progression: only what follows the prefix).
    Returns one result dict per item."""
    res = [{"key": it["key"], "progression": None, "progression_source": None, "progression_tries": 0,
            "rejected": [], "explanation": None, "explanation_source": None, "explanation_tries": 0,
            "first_try_errors": None, "failed_explanations": []} for it in items]
    for attempt in range(max_tries):  # 1. progression
        todo = [k for k, r in enumerate(res) if r["progression"] is None]
        if not todo:
            break
        texts = write_progressions([items[k]["question"] for k in todo], [progression_prefix(res[k]["key"]) for k in todo],
                                   attempt)
        for k, text in zip(todo, texts):
            r = res[k]
            r["progression_tries"] += 1
            prog = read_progression(text)
            why = check_progression(prog, r["key"])
            if why:
                r["rejected"].append({"why": why, "text": text[:200]})
            else:
                r["progression"], r["progression_source"] = prog, "model"
    for r in res:
        if r["progression"] is None:
            r["progression"], r["progression_source"] = fallback_progression(r["key"]), "fallback"
    for attempt in range(max_tries):  # 2. explanation + 3. guardrail
        todo = [k for k, r in enumerate(res) if r["explanation"] is None]
        if not todo:
            break
        questions = [explanation_question(res[k]["key"], res[k]["progression"]) for k in todo]
        for k, q, text in zip(todo, questions, write_explanations(questions, attempt)):
            r = res[k]
            r["explanation_tries"] += 1
            errors = explanation_problems(text, q["input"], r["key"])
            bad = not text.strip() or text.lstrip().startswith("{")
            if r["first_try_errors"] is None:
                r["first_try_errors"] = errors + ([{"type": "no plain-text answer"}] if bad else [])
            if errors or bad:
                r["failed_explanations"].append({"text": text, "errors": errors})
            else:
                r["explanation"], r["explanation_source"] = text.strip(), "model"
    for r in res:
        if r["explanation"] is None:
            r["explanation"], r["explanation_source"] = fallback_explanation(r["key"], r["progression"]), "fallback"
        q = explanation_question(r["key"], r["progression"])
        r["final_errors"] = explanation_problems(r["explanation"], q["input"], r["key"])
        r["status"] = "safe_default" if "fallback" in (r["progression_source"], r["explanation_source"]) else "ok"
        r["retry_count"] = (r["progression_tries"] - 1) + (r["explanation_tries"] - 1)
        report = {"progression": {"source": r["progression_source"], "model_tries": r["progression_tries"],
                                  "rejected": [x["why"] for x in r["rejected"]]},
                  "explanation": {"source": r["explanation_source"], "model_tries": r["explanation_tries"],
                                  "rejected": [sorted({e["type"] if "type" in e else e["check"] for e in x["errors"]})
                                               for x in r["failed_explanations"]]},
                  "checks": ["json schema (Pydantic)", "chord parse (Music21)", "allowed guitar chord dictionary",
                             "beginner diatonic profile (Music21)", "Roman numerals (Music21)",
                             "rule-engine checker (theory_facts)"]}
        r["answer"] = app_answer(r["key"], r["progression"], r["explanation"], r["status"], r["retry_count"], report)
        r["schema_errors"] = schema_errors(r["answer"])
    return res


# ---- the model, or a stand-in -------------------------------------------------------------------------

def model_writers(adapter, batch_size):
    import transformers
    from peft import PeftModel

    from inference_config import EVAL_SEED, generation_kwargs
    from load_model import load_base_model

    model, tokenizer = load_base_model()
    if model is None:
        sys.exit("No CUDA GPU here - run this on the training machine (or use --fake to test the code).")
    if adapter != "base":
        folder = adapter_folder(adapter)
        if not os.path.isfile(os.path.join(folder, "adapter_config.json")):
            sys.exit(f"Adapter folder not found: {folder}")
        model = PeftModel.from_pretrained(model, folder)
    model.eval()
    prog_gen = dict(generation_kwargs("json", interactive=True), max_new_tokens=PROG_MAX_NEW_TOKENS,
                    stop_strings=["]"], tokenizer=tokenizer)
    expl_gen = generation_kwargs("explanation", interactive=True)
    group = {"id": 0}

    def write_progressions(questions, prefixes, attempt):
        transformers.set_seed(EVAL_SEED + 100 * group["id"] + attempt)  # seeded sampling: the same answers on a rerun
        return generate_answers(model, tokenizer, questions, prog_gen, batch_size, prefixes, finish=lambda p, g: g)

    def write_explanations(questions, attempt):
        transformers.set_seed(EVAL_SEED + 100 * group["id"] + 50 + attempt)
        return generate_answers(model, tokenizer, questions, expl_gen, batch_size)

    return write_progressions, write_explanations, group


def fake_writers(kind, gold_by_key):
    """gold: the training answers' progressions and the program's explanation; broken: a 24-chord loop and an
    explanation with a wrong claim, every time (so every retry and fallback runs)."""
    def write_progressions(questions, prefixes, attempt):
        out = []
        for q in questions:
            key = tf.KEY_RE.search(q["input"]).group(1)
            prog = gold_by_key[key] if kind == "gold" else [tf.key_chord_names(key, tf.KEY_CHORDS)[0]] * 24
            out.append(" " + json.dumps(prog) + ', "explanation": "..."}')
        return out

    def write_explanations(questions, attempt):
        out = []
        for q in questions:
            key = tf.KEY_RE.search(q["input"]).group(1)
            prog = tf.extract_progression_chords(q["input"])
            out.append(fallback_explanation(key, prog) if kind == "gold"
                       else f"In {key}, {prog[0]} is the dominant and builds tension. Cmaj9 adds color.")
        return out
    return write_progressions, write_explanations, {"id": 0}


# ---- the test -------------------------------------------------------------------------------------------

def load_app_questions(split="test", limit=None):
    """The 500 app questions of the MF-Skills test split (the same as extra_eval.py --suite format)."""
    with open(os.path.join(config.MFSKILLS_DIR, f"mfskills_{split}.jsonl"), encoding="utf-8") as f:
        recs = [json.loads(line) for line in f if line.strip()]
    recs = [r for r in recs if r["output"].lstrip().startswith("{")]
    return recs[:limit] if limit else recs


def pct(n, d):
    return round(100 * n / (d or 1), 2)


tf_types = ("numeral", "invented_chord", "membership", "function", "guitar_shape", "no plain-text answer")


def _kind(e):
    return e.get("type") or e.get("check")


def aggregate(rows):
    n = len(rows)
    first_types = collections.Counter(t for r in rows for t in {_kind(e) for e in r["first_try_errors"]})
    obj_ok = 0
    for r in rows:
        try:
            obj = json.loads(r["answer"])
            obj_ok += all(k in obj for k in APP_FIELDS)
        except json.JSONDecodeError:
            pass
    first_pass = [r["progression_source"] == "model" and r["progression_tries"] == 1 and not r["first_try_errors"]
                  for r in rows]
    engine_only = sum(any(_kind(e) in tf_types for e in r["first_try_errors"]) and
                      not any(_kind(e) == "roman_numeral" for e in r["first_try_errors"]) for r in rows
                      if r["first_try_errors"])
    m21_only = sum(any(_kind(e) == "roman_numeral" for e in r["first_try_errors"]) and
                   not any(_kind(e) in tf_types for e in r["first_try_errors"]) for r in rows if r["first_try_errors"])
    return {
        "n": n,
        # the paper's guardrail metrics (Ch. III metric table)
        "theoretical_compliance_rate": pct(sum(first_pass), n),          # model's 1st progression + 1st explanation pass
        "guardrail_intervention_rate": pct(n - sum(first_pass), n),      # at least one model output rejected
        "safe_default_rate": pct(sum(r.get("status") == "safe_default" for r in rows), n),
        "final_schema_validity_pydantic": pct(sum(not r.get("schema_errors") for r in rows), n),
        "explanations_flagged_only_by_rule_engine": engine_only,
        "explanations_flagged_only_by_music21": m21_only,
        "progression_model_first_try": pct(sum(r["progression_source"] == "model" and r["progression_tries"] == 1
                                               for r in rows), n),
        "progression_model_any_try": pct(sum(r["progression_source"] == "model" for r in rows), n),
        "progression_fallback": pct(sum(r["progression_source"] == "fallback" for r in rows), n),
        "progression_rejections": dict(collections.Counter(x["why"] for r in rows for x in r["rejected"]).most_common()),
        "progression_distinct_chords": dict(sorted(collections.Counter(len(set(r["progression"])) for r in rows).items())),
        "progression_length": dict(sorted(collections.Counter(len(r["progression"]) for r in rows).items())),
        "explanation_first_try_error_free": pct(sum(not r["first_try_errors"] for r in rows), n),
        "explanation_first_try_answers_with_error_type": {t: pct(c, n) for t, c in first_types.most_common()},
        "explanation_model_any_try": pct(sum(r["explanation_source"] == "model" for r in rows), n),
        "explanation_fallback": pct(sum(r["explanation_source"] == "fallback" for r in rows), n),
        "final_explanation_error_free": pct(sum(not r["final_errors"] for r in rows), n),
        "final_answer_valid_json_all_fields": pct(obj_ok, n),
        "mean_progression_tries": round(sum(r["progression_tries"] for r in rows) / (n or 1), 2),
        "mean_explanation_tries": round(sum(r["explanation_tries"] for r in rows) / (n or 1), 2),
    }


def write_spot_check(name, rows, n, folder):
    rng = random.Random(config.SEED + 2)
    sample = sorted(rng.sample(rows, min(n, len(rows))), key=lambda r: r["i"])
    L = [f"# App answer spot check: {name}", "",
         f"{len(sample)} final app answers (seeded pick) from app_pipeline_{name}.json, as a student would see them. "
         "Read every music-theory statement: mark **OK** if all are right, **WRONG** if any is wrong, and copy the "
         "wrong sentence. 'program' means the program wrote that part (fallback), not the model.", "",
         "Reviewer: ____________________   Date: ____________", ""]
    for k, r in enumerate(sample, 1):
        L += [f"## {k}. {r['key']} (test question {r['i']})", "", f"**Request:** {r['request']}", "",
              f"**Progression** ({r['progression_source']}, {r['progression_tries']} model tries): "
              f"{' - '.join(r['progression'])}", "",
              f"**Explanation** ({r['explanation_source']}, {r['explanation_tries']} model tries): {r['explanation']}", "",
              "**Reviewer:** [ ] OK  [ ] WRONG  Wrong sentence: ______________________________", ""]
    path = os.path.join(folder, f"app_pipeline_spotcheck_{name}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print(f"  spot-check sheet ({len(sample)} answers) -> {path}")


def describe(s):
    return "\n".join([
        f"  PAPER METRICS: theoretical compliance (1st attempt passes) {s['theoretical_compliance_rate']}% | guardrail "
        f"intervention {s['guardrail_intervention_rate']}% | Safe Default {s['safe_default_rate']}% | final schema valid "
        f"(Pydantic) {s['final_schema_validity_pydantic']}%",
        f"  1st-try explanations flagged only by the rule engine {s['explanations_flagged_only_by_rule_engine']}, only by "
        f"Music21 {s['explanations_flagged_only_by_music21']}",
        f"  progression: model on the 1st try {s['progression_model_first_try']}% | model within {MAX_TRIES} tries "
        f"{s['progression_model_any_try']}% | program fallback {s['progression_fallback']}%",
        f"    rejected tries: {s['progression_rejections'] or 'none'}",
        f"    different chords: {s['progression_distinct_chords']} | length: {s['progression_length']}",
        f"  explanation: error-free on the 1st try {s['explanation_first_try_error_free']}% "
        f"(errors: {s['explanation_first_try_answers_with_error_type'] or 'none'}) | model within {MAX_TRIES} tries "
        f"{s['explanation_model_any_try']}% | program fallback {s['explanation_fallback']}%",
        f"  FINAL app answers: explanation error-free {s['final_explanation_error_free']}% | valid JSON with all "
        f"fields {s['final_answer_valid_json_all_fields']}%",
        f"  mean model tries: progression {s['mean_progression_tries']}, explanation {s['mean_explanation_tries']}"])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default="stage2", help="stage2 | stage1 | run1_stage2 | base | <adapter folder>")
    ap.add_argument("--fake", choices=["gold", "broken"], help="no model: stand-in answers (tests the code)")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--batch-size", type=int)
    ap.add_argument("--spot-check", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--tag", help="added to the result names (e.g. v2), so earlier results are kept")
    ap.add_argument("--split", default="test", choices=["test", "validation"],
                    help="(v2) validation = the development measure; test = the final one (report both)")
    args = ap.parse_args(argv)

    recs = load_app_questions(split=args.split, limit=args.limit)
    name = f"fake_{args.fake}" if args.fake else os.path.basename(os.path.normpath(args.adapter))
    name += ("" if args.split == "test" else f"_{args.split}") + (f"_{args.tag}" if args.tag else "")
    out = args.out or os.path.join(EVAL_DIR, f"app_pipeline_{name}.json")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    partial = out[:-5] + ".partial.jsonl" if out.endswith(".json") else out + ".partial.jsonl"
    meta = {"source": name, "n": len(recs), "max_tries": MAX_TRIES, "group": GROUP, "facts_version": tf.FACTS_VERSION,
            "split": args.split, "guard": GUARD_VERSION}
    fingerprint = None if args.fake else adapter_fingerprint(args.adapter)
    if fingerprint:
        meta["adapter_sha256"] = fingerprint
    print(f"app pipeline test: {len(recs)} app questions (MF-Skills test) | model: {name} | up to {MAX_TRIES} tries "
          "per step, then the program's fallback")
    if stop_requested():
        print("Stop for today already requested - not starting.")
        return PAUSED_EXIT_CODE
    if args.fake:
        gold = {}
        for r in recs:
            o = json.loads(r["output"])
            gold.setdefault(o["key"], o["progression"])
        write_p, write_e, group = fake_writers(args.fake, gold)
    else:
        write_p, write_e, group = model_writers(args.adapter, max(1, args.batch_size or config.EVAL_BATCH_SIZE))
    done = load_partial(partial, meta)
    if done:
        print(f"  continuing: {len(done)} of {len(recs)} answers were saved earlier")
    else:
        with open(partial, "w", encoding="utf-8") as f:
            f.write(json.dumps({"meta": meta}) + "\n")
    t0 = time.time()
    with open(partial, "a", encoding="utf-8") as f:
        for gid, start in enumerate(range(0, len(recs), GROUP)):
            idx = list(range(start, min(start + GROUP, len(recs))))
            if all(i in done for i in idx):
                continue
            if stop_requested():
                print(f"  stop for today: {len(done)} of {len(recs)} answers saved - the next run continues here")
                return PAUSED_EXIT_CODE
            group["id"] = gid
            items = [{"key": json.loads(recs[i]["output"])["key"], "question": recs[i]} for i in idx]
            for i, r in zip(idx, answer_questions(items, write_p, write_e)):
                row = {"i": i, "request": recs[i]["instruction"], **r}
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                done[i] = row
            s = aggregate([done[i] for i in sorted(done)])
            print(f"  [{len(done)}/{len(recs)}] progression by the model {s['progression_model_any_try']}% | explanation "
                  f"1st try error-free {s['explanation_first_try_error_free']}% | final error-free "
                  f"{s['final_explanation_error_free']}% | {time.time() - t0:.0f} s this run", flush=True)
    rows = [done[i] for i in sorted(done)]
    result = {**aggregate(rows), "source": name, "split": args.split, "guard": GUARD_VERSION,
              "facts_version": tf.FACTS_VERSION, "predictions": rows}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    os.remove(partial)
    if args.spot_check:
        write_spot_check(name, rows, config.EXPLANATION_SPOT_CHECK, os.path.dirname(out) or ".")
    print(f"\nApp pipeline ({name}):\n{describe(result)}\n  wrote -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
