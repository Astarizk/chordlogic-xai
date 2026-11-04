"""Next-Chord Accuracy on the Chordonomicon test split, and the Stage 1 -> Stage 2 "forgetting delta".

Paper (Ch. III): "the study measures Chordonomicon next-chord accuracy both after Stage 1 and after
Stage 2". Next-Chord Accuracy scores only the `prediction` field of the model's JSON answer.

    python next_chord_eval.py --adapter stage1                  # after Stage 1 -> outputs/eval/next_chord_stage1.json
    python next_chord_eval.py --adapter stage2                  # after Stage 2 -> outputs/eval/next_chord_stage2.json
    python next_chord_eval.py --compare stage1 stage2           # the forgetting delta (percentage points)
    python next_chord_eval.py --fake repeat-last                # baseline "repeat the last chord", no model needed
    python next_chord_eval.py --fake most-common                # baseline "always the most common answer in train"
    python next_chord_eval.py --fake bigram                     # baseline "the chord that most often follows the last one"
    python next_chord_eval.py --adapter base                    # Llama 3.2 3B without any fine-tuning
    python next_chord_eval.py --fake gold --limit 50            # self-test of the scoring (must give 100%)
    python next_chord_eval.py --adapter stage2 --prefill        # the answer starts as {"task": "next_chord
                                                                #   (inference_prefill.py) -> next_chord_stage2_prefill.json
    python next_chord_eval.py --adapter stage2 --prefill fields # the program writes the JSON up to the chord from the
                                                                #   question, the model only the chord (the app method)
                                                                #   -> next_chord_stage2_fieldfill.json

Options: --split test|validation (default test), --limit N (first N examples, for a quick check),
--adapter stage1|stage2|base|<folder>, --save-predictions (adds every answer to the result file),
--batch-size N (questions answered together; default config.EVAL_BATCH_SIZE), --prefill [start|fields], --out FILE.
Decoding is the paper's deterministic evaluation mode: greedy, seed 42, max_new_tokens 256
(inference_config.generation_kwargs("json", interactive=False)).
Added 2026-10-14: every answer's raw text is kept (partial file; result file with --save-predictions), and the
result counts what kind of answer each one was (answer_kinds: right chord, wrong chord, no JSON at all, ...).
"""

# =====================================================================================================
# PLAIN-ENGLISH GUIDE - checking how well the model predicts the next chord
# -----------------------------------------------------------------------------------------------------
# The Chordonomicon test split has 1,200 "predict the next chord" questions with the right answer
# (the `prediction` in the record's JSON). This script asks the trained model each question, reads the
# chord out of its JSON answer, and counts how often it is right.
#   - exact match          : the same chord name (the paper's Next-Chord Accuracy)
#   - same chord, any spelling : e.g. "C#" for "Db" (NOT IN PAPER, extra detail)
#   - shares >= 2 notes    : e.g. "Am" for "C" (NOT IN PAPER; close to, but maybe not exactly, the
#                            "note-sharing" figure of the Chordonomicon benchmark, 75.45%)
#   - valid JSON           : how often the answer was readable JSON at all
# Run it once after Stage 1 and once after Stage 2, then --compare: if Stage 2 lowered the accuracy, the
# difference is the "forgetting" the paper wants measured. --fake runs without any model: "gold" must
# score 100% (tests the scoring); "repeat-last", "most-common" and "bigram" are simple baselines worth reporting
# next to the model (added 2026-10-09: the model should beat them by a clear margin). "bigram" looks up, in the
# Stage 1 training data, which chord most often comes right after the last chord of the question.
# --prefill (added 2026-10-14): the program writes the start of the JSON answer and the model the rest. "start" gives
# only {"task": "next_chord; "fields" gives everything the app knows from the question (genre, section, key, chords
# so far) up to "prediction": " - the model writes only the chord (the way the app asks). It shows whether a model
# that "forgot" the JSON format still knows the chord. The normal run (without --prefill) stays the paper's measure.
# =====================================================================================================

import argparse
import collections
import hashlib
import json
import os
import re
import sys
import time

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

import config

EVAL_DIR = os.path.join(config.OUTPUTS_DIR, "eval")

# ---- chord notes (pitch classes) for the relaxed scores -------------------------------------------
_PC = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "Fb": 4, "E#": 5, "F": 5, "F#": 6, "Gb": 6,
       "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11, "Cb": 11, "B#": 0}
_INTERVALS = {"": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "m7": (0, 3, 7, 10), "maj7": (0, 4, 7, 11)}
_CHORD_RE = re.compile(r"^([A-G][#b]?)(maj7|m7|m|7)?(?:/([A-G][#b]?))?$")


def chord_notes(chord):
    """(root pitch class, frozenset of pitch classes, bass pitch class) or None if the chord cannot be read."""
    m = _CHORD_RE.match((chord or "").strip())
    if not m:
        return None
    root, quality, bass = m.group(1), m.group(2) or "", m.group(3)
    notes = {(_PC[root] + i) % 12 for i in _INTERVALS[quality]}
    if bass:
        notes.add(_PC[bass])
    return _PC[root], frozenset(notes), _PC[bass] if bass else _PC[root]


def read_prediction(text):
    """(json_ok, prediction) from the model's answer: the first {...} block, parsed as JSON."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return False, None
    try:
        obj = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return False, None
    pred = obj.get("prediction") if isinstance(obj, dict) else None
    if isinstance(pred, list):  # a model may answer ["G"]
        pred = pred[0] if pred else None
    return True, (pred.strip() if isinstance(pred, str) else None)


def score(pred, gold):
    exact = pred == gold
    p, g = chord_notes(pred), chord_notes(gold)
    same = bool(p and g and p == g)
    shares2 = bool(p and g and len(p[1] & g[1]) >= 2)
    return exact, same, shares2


# Added 2026-10-14: what kind of answer it was (the first run could not show why Stage 2 scored 0%).
ANSWER_KINDS = ("right chord", "wrong chord", "unreadable chord", "JSON without prediction", "broken JSON",
                "no JSON (plain text)", "no JSON or broken JSON (text not saved)")


def answer_kind(row):
    """One of ANSWER_KINDS for a scored answer (rows saved before 2026-10-14 have no text, hence the last kind)."""
    if row["exact"]:
        return "right chord"
    if row["prediction"]:
        return "wrong chord" if chord_notes(row["prediction"]) else "unreadable chord"
    if row["json_ok"]:
        return "JSON without prediction"
    if "answer" not in row:
        return "no JSON or broken JSON (text not saved)"
    return "broken JSON" if "{" in row["answer"] else "no JSON (plain text)"


# ---- the examples ----------------------------------------------------------------------------------

def load_examples(split, limit):
    path = os.path.join(config.CHORDONOMICON_DIR, f"chordonomicon_{split}.jsonl")
    with open(path, encoding="utf-8") as f:
        recs = [json.loads(line) for line in f if line.strip()]
    recs = [r for r in recs if r["task_type"] == "next_chord_prediction"]
    return recs[:limit] if limit else recs


def gold_of(rec):
    return json.loads(rec["output"])["prediction"]


# ---- answer sources: a real model, or a fake one for testing --------------------------------------

def train_chord_counts():
    """From the Stage 1 training data: how often each chord is the answer to a next-chord question, and for every
    chord, how often each chord comes right after it in the training progressions."""
    answers, after = collections.Counter(), collections.defaultdict(collections.Counter)
    with open(os.path.join(config.CHORDONOMICON_DIR, "chordonomicon_train.jsonl"), encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            rec = json.loads(line)
            out = json.loads(rec["output"])
            if rec["task_type"] == "next_chord_prediction":
                answers[out["prediction"]] += 1
            chords = out.get("full_progression") or out.get("progression") or []
            for a, b in zip(chords, chords[1:]):
                after[a][b] += 1
    return answers, after


def fake_answerer(kind):
    if kind in ("most-common", "bigram"):
        answers, after = train_chord_counts()
        most_common = answers.most_common(1)[0][0]

    def answer(rec):
        if kind == "gold":
            return rec["output"]
        so_far = re.search(r"progression_so_far:\s*(.+)$", rec["input"]).group(1).split()
        if kind == "repeat-last":
            pred = so_far[-1]
        elif kind == "most-common":
            pred = most_common
        else:  # bigram; a chord never seen in training falls back to the most common answer
            pred = after[so_far[-1]].most_common(1)[0][0] if after[so_far[-1]] else most_common
        return json.dumps({"task": "next_chord", "prediction": pred})
    return answer


def adapter_folder(adapter):
    return {"stage1": config.STAGE1_BEST_DIR, "stage2": config.STAGE2_BEST_DIR,
            "run1_stage2": config.RUN1_STAGE2_DIR}.get(adapter, adapter)  # run1_stage2: 2026-10-14


def adapter_fingerprint(adapter):
    """Added 2026-10-10: a short fingerprint of the adapter's weights file. Saved answers are only reused if they
    came from exactly the same adapter (Stage 1 was trained further after its first evaluation had started)."""
    path = os.path.join(adapter_folder(adapter), "adapter_model.safetensors")
    if adapter == "base" or not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()[:16]


def generate_answers(model, tokenizer, recs, gen, batch_size, prefixes=None, finish=None, transform_input=None):
    """Added 2026-10-14 (shared by model_answerer, the Stage 2 forgetting monitor and explanation_eval.py): the
    model's answers to the records' questions, `batch_size` at a time. The shorter prompts get padding on the LEFT
    (with an attention mask), so every answer starts right after its own prompt.
    prefixes: the start of each answer, written by the program (inference_prefill.py); finish(prefix, generated) -> the
    whole answer (default: prefix + generated). transform_input(input text) -> the input the model is shown."""
    import torch

    from dataset_prep import record_to_messages
    from inference_prefill import full_answer, prompt_ids

    prefixes = prefixes or [""] * len(recs)
    finish = finish or full_answer
    answers = []
    for start in range(0, len(recs), max(1, batch_size)):
        seqs = []
        for rec, prefix in zip(recs[start:start + batch_size], prefixes[start:start + batch_size]):
            if transform_input:
                rec = {**rec, "input": transform_input(rec.get("input", ""))}
            messages = record_to_messages(rec)[:-1]  # system + user; the model writes the assistant turn
            if prefix:  # 2026-10-14: prompt + the start of the answer, tokenized as one text
                seqs.append(prompt_ids(messages, tokenizer, prefix))
                continue
            ids = tokenizer.apply_chat_template(messages, add_generation_prompt=True, return_tensors="pt",
                                                return_dict=True, **config.CHAT_TEMPLATE_KWARGS)
            seqs.append(ids["input_ids"][0])
        width = max(len(s) for s in seqs)
        input_ids = torch.full((len(seqs), width), tokenizer.pad_token_id, dtype=torch.long)
        mask = torch.zeros((len(seqs), width), dtype=torch.long)
        for k, s in enumerate(seqs):
            input_ids[k, width - len(s):] = s
            mask[k, width - len(s):] = 1
        with torch.no_grad():
            out = model.generate(input_ids=input_ids.to(model.device), attention_mask=mask.to(model.device), **gen,
                                 use_cache=True, pad_token_id=tokenizer.pad_token_id)
        answers += [finish(p, tokenizer.decode(o[width:], skip_special_tokens=True))
                    for p, o in zip(prefixes[start:start + batch_size], out)]
    return answers


def model_answerer(adapter, prefill=None, batch_size=None):
    """prefill (added 2026-10-14, inference_prefill.py): None = the model writes the whole answer (the paper's
    measure); "start" = the program writes {"task": "next_chord and the model the rest; "fields" = the program writes
    the JSON up to the chord from the question, the model only the chord, and the program closes the JSON.
    The returned text is always the whole answer. batch_size: questions answered together."""
    import transformers
    from peft import PeftModel

    from inference_config import EVAL_SEED, generation_kwargs
    from inference_prefill import (ANSWER_PREFIX, FIELD_MAX_NEW_TOKENS, close_field_answer, full_answer,
                                   next_chord_field_prefix)
    from load_model import load_base_model

    if prefill == "start":
        prefix_of, finish = (lambda rec: ANSWER_PREFIX["next_chord_prediction"]), full_answer
    elif prefill == "fields":
        prefix_of, finish = (lambda rec: next_chord_field_prefix(rec["input"])), close_field_answer
    else:
        prefix_of, finish = (lambda rec: ""), full_answer

    model, tokenizer = load_base_model()
    if model is None:
        sys.exit("No CUDA GPU here - run this on the training machine (or use --fake to test the scoring).")
    folder = adapter_folder(adapter)
    if adapter != "base":
        if not os.path.isdir(folder):
            sys.exit(f"Adapter folder not found: {folder}")
        model = PeftModel.from_pretrained(model, folder)
    model.eval()
    gen = generation_kwargs("json", interactive=False)
    if prefill == "fields":
        gen["max_new_tokens"] = FIELD_MAX_NEW_TOKENS  # only the chord is written
    transformers.set_seed(EVAL_SEED)

    def answer(rec):
        return answer_batch([rec])[0]

    def answer_batch(recs):
        """Added 2026-10-10: several questions in one go (generate_answers: padding on the left)."""
        return generate_answers(model, tokenizer, recs, gen, len(recs), [prefix_of(rec) for rec in recs], finish)

    answer.batch = answer_batch
    answer.batch_size = max(1, batch_size or config.EVAL_BATCH_SIZE)
    return answer


# ---- run / compare ---------------------------------------------------------------------------------

# 2026-10-08: daily sessions. Every answer is appended to <result>.partial.jsonl as soon as it is scored, a stop
# for today (the same environment variables as trainer_common.StopForTodayCallback) is checked between answers,
# and a later run continues after the last saved answer. The final numbers are computed from the saved answers,
# so a run split over several days gives exactly the same result as one run.
STOP_AT_ENV, STOP_FILE_ENV, PAUSED_EXIT_CODE = "CHORDLOGIC_STOP_AT", "CHORDLOGIC_STOP_FILE", 3


def stop_requested():
    deadline, stop_file = os.environ.get(STOP_AT_ENV), os.environ.get(STOP_FILE_ENV)
    return bool((deadline and time.time() >= float(deadline)) or (stop_file and os.path.exists(stop_file)))


def load_partial(path, meta):
    """Saved answers of an earlier, unfinished run with the same settings (else nothing)."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        lines = [json.loads(line) for line in f if line.strip()]
    if not lines or lines[0].get("meta") != meta:
        return {}
    return {r["i"]: r for r in lines[1:]}


def aggregate(rows, save_predictions):
    totals = collections.Counter()
    by_genre = collections.defaultdict(collections.Counter)
    for r in rows:
        for c in (totals, by_genre[r["genre"]]):
            c["n"] += 1
            c["json_ok"] += r["json_ok"]
            c["exact"] += r["exact"]
            c["same_chord"] += r["same_chord"]
            c["shares_2_notes"] += r["shares_2_notes"]

    def pct(c):
        n = c["n"] or 1
        return {"n": c["n"], "next_chord_accuracy_exact": round(100 * c["exact"] / n, 2),
                "same_chord_any_spelling": round(100 * c["same_chord"] / n, 2),
                "shares_2_notes": round(100 * c["shares_2_notes"] / n, 2),
                "json_valid": round(100 * c["json_ok"] / n, 2)}
    result = {**pct(totals), "by_genre": {g: pct(c) for g, c in sorted(by_genre.items())}}
    kinds = collections.Counter(answer_kind(r) for r in rows)  # 2026-10-14
    result["answer_kinds"] = {k: kinds[k] for k in ANSWER_KINDS if kinds[k]}
    if save_predictions:
        result["predictions"] = [{**{k: r[k] for k in ("input", "gold", "prediction", "json_ok", "exact")},
                                  "kind": answer_kind(r), "answer": r.get("answer")} for r in rows]
    return result


def evaluate(examples, answer, partial_path, meta, save_predictions):
    """Scores every example (continuing after saved ones). Returns the result, or None if stopped for today."""
    done = load_partial(partial_path, meta)
    if done:
        print(f"  continuing: {len(done)} of {len(examples)} answers were saved earlier")
    else:
        with open(partial_path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"meta": meta}) + "\n")
    t0, new, shown = time.time(), 0, 0
    todo = [i for i in range(len(examples)) if i not in done]
    size = getattr(answer, "batch_size", 1)  # 2026-10-10: the model answers several questions at once
    with open(partial_path, "a", encoding="utf-8") as f:
        for start in range(0, len(todo), size):
            if stop_requested():
                print(f"  stop for today: {len(done)} of {len(examples)} answers saved - the next run continues here")
                return None
            chunk = todo[start:start + size]
            texts = answer.batch([examples[i] for i in chunk]) if size > 1 else [answer(examples[chunk[0]])]
            for i, text in zip(chunk, texts):
                save_answer(f, done, i, examples[i], text)
                new += 1
            if new // 50 > shown or len(done) == len(examples):
                shown = new // 50
                acc = 100 * sum(r["exact"] for r in done.values()) / len(done)
                print(f"  [{len(done)}/{len(examples)}] exact so far {acc:.2f}% | {time.time() - t0:.0f} s this run")
    return aggregate([done[i] for i in sorted(done)], save_predictions)


def save_answer(f, done, i, rec, text):
    """Scores one answer and appends it to the partial file at once."""
    json_ok, pred = read_prediction(text)
    gold = gold_of(rec)
    exact, same, shares2 = score(pred, gold)
    row = {"i": i, "genre": rec["metadata"].get("genre", "?"), "input": rec["input"], "gold": gold,
           "prediction": pred, "json_ok": json_ok, "exact": exact, "same_chord": same,
           "shares_2_notes": shares2, "answer": text}  # 2026-10-14: the raw answer is kept
    f.write(json.dumps(row, ensure_ascii=False) + "\n")
    f.flush()
    done[i] = row


def result_path(name):
    return name if name.endswith(".json") else os.path.join(EVAL_DIR, f"next_chord_{name}.json")


def compare(a, b):
    ra, rb = (json.load(open(result_path(x), encoding="utf-8")) for x in (a, b))
    a, b = (os.path.basename(x).removesuffix(".json").removeprefix("next_chord_") for x in (a, b))
    print(f"{'':28}{a:>12}{b:>12}{'change':>10}")
    for k in ("next_chord_accuracy_exact", "same_chord_any_spelling", "shares_2_notes", "json_valid"):
        print(f"{k:28}{ra[k]:>11.2f}%{rb[k]:>11.2f}%{rb[k] - ra[k]:>+9.2f}")
    delta = rb["next_chord_accuracy_exact"] - ra["next_chord_accuracy_exact"]
    print(f"\nForgetting delta (exact, {b} - {a}): {delta:+.2f} percentage points"
          + ("  (negative = Stage 2 lost next-chord skill)" if delta < 0 else ""))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default="stage1", help="stage1 | stage2 | base | <adapter folder>")
    ap.add_argument("--fake", choices=["gold", "repeat-last", "most-common", "bigram"],
                    help="no model: test the scoring / a simple baseline")
    ap.add_argument("--split", default="test", choices=["test", "validation"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--save-predictions", action="store_true")
    ap.add_argument("--out", help="result file (default outputs/eval/next_chord_<adapter or fake>.json)")
    ap.add_argument("--compare", nargs=2, metavar=("A", "B"), help="compare two result files / names")
    ap.add_argument("--prefill", nargs="?", const="start", choices=["start", "fields"],
                    help="(2026-10-14) the program writes the start of the JSON answer: 'start' = only the task "
                         "(-> <adapter>_prefill), 'fields' = everything up to the chord (-> <adapter>_fieldfill)")
    ap.add_argument("--batch-size", type=int, help="questions answered together (default config.EVAL_BATCH_SIZE)")
    args = ap.parse_args(argv)

    if args.compare:
        compare(*args.compare)
        return 0
    if args.prefill and args.fake:
        ap.error("--prefill needs a model (it cannot be used with --fake)")
    examples = load_examples(args.split, args.limit)
    name = f"fake_{args.fake}" if args.fake else os.path.basename(os.path.normpath(args.adapter))
    name += {"start": "_prefill", "fields": "_fieldfill"}.get(args.prefill, "")
    print(f"{len(examples)} next-chord examples ({args.split}) | answers from: {name}"
          + {"start": ' | every answer starts with: {"task": "next_chord',
             "fields": " | the program writes the answer up to the chord, the model only the chord"}.get(args.prefill, ""))
    out = args.out or result_path(name)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    partial = out[:-5] + ".partial.jsonl" if out.endswith(".json") else out + ".partial.jsonl"
    meta = {"source": name, "split": args.split, "n": len(examples)}
    if args.prefill:
        meta["prefill"] = args.prefill
    fingerprint = None if args.fake else adapter_fingerprint(args.adapter)
    if fingerprint:  # 2026-10-10: answers saved from a different adapter are not reused
        meta["adapter_sha256"] = fingerprint
    if stop_requested():
        print("Stop for today already requested - not starting.")
        return PAUSED_EXIT_CODE
    answer = (fake_answerer(args.fake) if args.fake
              else model_answerer(args.adapter, prefill=args.prefill, batch_size=args.batch_size))
    result = evaluate(examples, answer, partial, meta, args.save_predictions)
    if result is None:
        return PAUSED_EXIT_CODE
    result.update(source=name, split=args.split)
    if args.prefill:
        result["prefill"] = args.prefill
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    os.remove(partial)
    print(f"\nNext-Chord Accuracy (exact): {result['next_chord_accuracy_exact']}% | same chord any spelling: "
          f"{result['same_chord_any_spelling']}% | shares 2+ notes: {result['shares_2_notes']}% | "
          f"valid JSON: {result['json_valid']}%")
    print("  answers: " + " | ".join(f"{k} {v}" for k, v in result["answer_kinds"].items()))
    print(f"  wrote -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
