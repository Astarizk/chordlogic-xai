"""One answer of POST /api/generate: read the request, run the part it needs, check the result, build the response.

  chord_lookup             the guitar chord dictionary (no model)
  progression_generation   app_pipeline.answer_questions: the evaluated two-step pipeline (model chords -> guardrail ->
                           model explanation with facts -> checker -> Safe Default), one question
  progression_explanation  the pipeline's explanation step for the learner's progression: facts in the question, the
                           checker (rule engine + Music21), up to 3 tries, then the rule engine's explanation
  next_chord               the Stage 1 next-chord question with the JSON written up to the chord (greedy, as in the
                           next-chord test); Music21 + the dictionary check the chord; else a rule-built chord
  concept                  friendly.concept_answer: rule-written plain answers ("What is an A minor?"), no model
  learner_note / help      fixed texts (the statement itself goes to session memory)
The chat text of every answer is put together by friendly.compose: an acknowledgement of what the learner said, any
concept answers, the progression, a plain one-line summary from the computed facts, the model's checked explanation,
and a next step.
Every model call gets the session's "Relevant learner context" block in its system prompt (settings.MEMORY_IN_PROMPT).
A model error (for example out of GPU memory) never reaches the learner: the answer falls back to the Safe Default
and the validation report names the error.
"""

import json
import logging
import time

import settings  # noqa: F401  (puts model_code/ on the import path first)

import app_pipeline as ap
import friendly
import guitar_chords as gc
import music21_guard as m21g
import theory_facts as tf
from intent import find_key, infer_key, numerals_to_chords, read_request
from memory import new_session_id

log = logging.getLogger("chordlogic")

HELP_TEXT = ("I can show a chord on the fretboard, suggest a beginner progression in a key and explain it, explain a "
             "progression you give me, or suggest the next chord. Try:\n"
             "• \"Show me a C chord\"\n• \"Give me a progression in G major\"\n• \"Explain C G Am F\"\n"
             "• \"What comes after C G Am?\"\nGood first chords: Em, Am, C, G and D.")
GENERATION_INSTRUCTION = "Give me a beginner chord progression in {key} and explain it."  # a training wording
EXPLANATION_INSTRUCTIONS = {  # one training wording per question type (MF-SKILLS Stage 2 data)
    "function": ap.EXPLAIN_INSTRUCTION,
    "steps": "Explain this progression step by step.",
    "why": "Why does this progression sound the way it does?",
    "role": "What is the role of {focus} in this progression?",
    "numeral": "What does the Roman numeral {numeral} stand for in {key}?",
}
NEXT_INSTRUCTION = "Predict the next chord in this beginner {genre} chord progression for acoustic guitar."
CHECKS = ["json schema (Pydantic)", "chord parse (Music21)", "allowed guitar chord dictionary",
          "beginner diatonic profile (Music21)", "Roman numerals (Music21)", "rule-engine checker (theory_facts)"]
MAX_EXPLAIN_CHORDS = 12


# ---- chord names and shapes ------------------------------------------------------------------------------

def chord_name(chord):
    root, q, bass = tf.CHORD_PARTS_RE.match(chord).groups()
    words = {"": "major", "m": "minor", "7": "dominant 7th", "m7": "minor 7th", "maj7": "major 7th"}[q or ""]
    return f"{root} {words}" + (f" with {bass} in the bass" if bass else "")


def shape_entry(chord):
    """The dictionary shape plus the barre the fretboard view draws (string 0 = low E)."""
    s = gc.shape(chord)
    on = [i for i, f in enumerate(s["frets"]) if f == s["base_fret"] and f > 0]
    barres = ([{"fret": s["base_fret"], "fromString": on[0], "toString": on[-1], "finger": 1}]
              if s["type"] == "barre" and len(on) > 1 else [])
    return {"name": chord_name(chord), **s, "barres": barres}


def chord_notes(chord):
    root, q, bass = tf.CHORD_PARTS_RE.match(chord).groups()
    spell = tf.FLAT_SPELLING if "b" in root else tf.SHARP_SPELLING
    notes = [spell[(tf.PITCH_CLASS[root] + i) % 12] for i in tf.INTERVALS[q or ""]]
    return [root] + notes[1:] + ([bass] if bass and bass not in notes else [])


def related_chords(chord):
    """Chords a learner meets next to this one: its key's IV, V and vi (major), iv, v and VI (minor), or for a
    dominant seventh the chord it resolves to."""
    root, q, bass = tf.CHORD_PARTS_RE.match(chord).groups()
    q = q or ""
    if q == "7":
        tonic = tf.SHARP_SPELLING[(tf.PITCH_CLASS[root] + 5) % 12]
        key = f"{tonic} major"
    else:
        key = f"{root} {'minor' if q in ('m', 'm7') else 'major'}"
    if key.split()[0] not in tf.PITCH_CLASS:
        return []
    names = tf.key_chord_names(key, tf.KEY_CHORDS)
    picks = [names[i] for i in ((3, 4, 5) if key.endswith("major") else (2, 3, 5))]
    if q == "7":
        picks = [names[0]] + picks[:2]
    return [c for c in dict.fromkeys(picks) if c != chord and gc.shape(c)][:4]


def shapes_of(chords):
    return {c: shape_entry(c) for c in dict.fromkeys(chords) if gc.shape(c)}


def numerals_text(prog, numerals):
    return f"{' – '.join(prog)} ({' – '.join(numerals)})" if numerals else " – ".join(prog)


# ---- the model, guarded ------------------------------------------------------------------------------------

class Guarded:
    """The engine's calls with error handling: after the first error every call returns "" (an answer the checks
    reject), so the pipeline falls back to its Safe Default instead of failing the request."""

    def __init__(self, engine, context):
        self.engine, self.context, self.error = engine, context, None
        self.calls = 0

    def _call(self, fn, *args):
        if self.error:
            return ""
        self.calls += 1
        try:
            return fn(*args, self.context)
        except Exception as e:  # noqa: BLE001  (an OOM or any model failure must not reach the learner)
            self.error = type(e).__name__
            log.exception("model call failed")
            return ""

    def progression(self, question, prefix):
        return self._call(self.engine.progression, question, prefix)

    def explanation(self, question):
        return self._call(self.engine.explanation, question)

    def next_chord(self, question):
        return self._call(self.engine.next_chord, question)


# ---- the intents -------------------------------------------------------------------------------------------

def do_lookup(req, **_):
    chord = req.chords[0]
    s = gc.shape(chord)
    where = ("an open chord in first position" if s["type"] == "open"
             else f"a barre chord ({s['form']}) with the barre at fret {s['base_fret']}")
    strings = " ".join("x" if f < 0 else str(f) for f in s["frets"])
    text = (f"Here is {chord} ({chord_name(chord)}), {where}. Its notes are {', '.join(chord_notes(chord))}.\n"
            f"Strings from low E to high E: {strings}  (x = do not play, 0 = open string).")
    return {"status": "ok", "progression": [chord], "roman_numerals": [], "explanation": text, "text": text,
            "related": related_chords(chord), "report": {"source": "chord dictionary",
                                                         "checks": ["allowed guitar chord dictionary"]}}


def do_generation(req, model, memory_records, **_):
    key, note = req.key, ""
    if not key:
        for r in memory_records:  # the key the learner has been practising in (session memory)
            k, _ = find_key(r["content"]) if r["memory_type"] == "current_goal" else (None, None)
            if k:
                key, req.key_source = k, "memory"
                break
    if not key:
        key, req.key_source, note = "C major", "default", "\n\n(You did not name a key, so I used C major.)"
    item = {"key": key, "question": ap.app_question(key, GENERATION_INSTRUCTION.format(key=key))}

    def write_progressions(questions, prefixes, attempt):
        return [model.progression(q, p) for q, p in zip(questions, prefixes)]

    def write_explanations(questions, attempt):
        return [model.explanation(q) for q in questions]

    res = ap.answer_questions([item], write_progressions, write_explanations)[0]
    answer = json.loads(res["answer"])
    report = dict(answer["validation_report"], final_errors=res["final_errors"], schema_errors=res["schema_errors"])
    if req.genre:
        report["genre_note"] = ("version 1 keeps the evaluated app question, which has no genre: the genre is "
                                "recorded but not given to the model")
    prog, nums = answer["progression"], answer["roman_numerals"]
    text = f"Here is a beginner progression in {key}: {numerals_text(prog, nums)}.\n\n{answer['explanation']}{note}"
    return {"status": answer["status"], "key": key, "progression": prog, "roman_numerals": nums,
            "explanation": answer["explanation"], "text": text, "note": note, "retry_count": answer["retry_count"],
            "report": report}


def explain(model, key, prog, instruction):
    """The pipeline's explanation step for one progression. Returns (explanation, report, retries, status)."""
    question = {"instruction": instruction, "input": tf.add_facts(f"key: {key}; progression: {' - '.join(prog)}"),
                "output": ""}
    rejected, text = [], None
    for _ in range(ap.MAX_TRIES):
        candidate = model.explanation(question)
        errors = ap.explanation_problems(candidate, question["input"], key)
        bad = not candidate.strip() or candidate.lstrip().startswith("{")
        if errors or bad:
            rejected.append(sorted({e["type"] if "type" in e else e["check"] for e in errors}) or ["no plain-text answer"])
            if model.error:
                break
        else:
            text = candidate.strip()
            break
    source = "model" if text else "fallback"
    text = text or ap.fallback_explanation(key, prog)
    final_errors = ap.explanation_problems(text, question["input"], key)
    report = {"explanation": {"source": source, "model_tries": len(rejected) + (source == "model"),
                              "rejected": rejected}, "checks": CHECKS[1:], "final_errors": final_errors}
    return text, report, max(0, len(rejected) + (source == "model") - 1), ("ok" if source == "model" else "safe_default")


def do_explanation(req, model, **_):
    prog = req.chords[:MAX_EXPLAIN_CHORDS]
    key, note = req.key, ""
    kind, extra = req.explanation_type, {}
    if kind == "numeral":
        chord = (numerals_to_chords(req.numeral, key) or [None])[0]
        if not chord:
            text = (f"{req.numeral} is outside the numerals I explain in {key}. "
                    f"Try I, ii, iii, IV, V or vi (major keys) or i, III, iv, v, VI or VII (minor keys).")
            return {"status": "ok", "intent": "help", "progression": [], "roman_numerals": [], "explanation": text,
                    "text": text, "report": {"source": "fixed text"}}
        if len(prog) < 2:
            prog = ap.fallback_progression(key)
        if chord not in prog:
            prog = prog + [chord]
        extra = {"numeral": req.numeral, "key": key}
    if not key:
        key, req.key_source = infer_key(prog), "inferred"
        note = f"\n\n(You did not name a key, so I read these chords in {key}.)"
    if kind == "role" and req.focus not in prog:
        kind = "function"
    instruction = EXPLANATION_INSTRUCTIONS[kind].format(focus=req.focus, **extra) if kind != "numeral" else \
        EXPLANATION_INSTRUCTIONS["numeral"].format(**extra)
    text, report, retries, status = explain(model, key, prog, instruction)
    report["question_type"] = kind
    nums = m21g.roman_numerals(prog, key)
    return {"status": status, "key": key, "progression": prog, "roman_numerals": nums, "explanation": text,
            "text": f"{numerals_text(prog, nums)} in {key}.\n\n{text}{note}", "note": note, "retry_count": retries,
            "report": report}


def do_concept(req, **_):
    """A plain answer written by the rules (friendly.concept_answer): no model, correct by construction."""
    text = friendly.concept_answer(req)
    prog = [req.subject] if req.subject else []
    return {"status": "ok", "key": req.key, "progression": prog, "roman_numerals": [], "explanation": text,
            "text": text, "related": related_chords(req.subject) if req.subject else [],
            "report": {"source": "beginner guide (rules)", "concepts": req.concepts, "subject": req.subject}}


def do_next_chord(req, model, memory_records, memory, **_):
    so_far = req.chords[-8:]
    key, note = req.key, ""
    if not key:
        key, req.key_source = infer_key(so_far), "inferred"
        note = f" (I read these chords in {key}.)"
    genre, used_memory = req.genre, False
    if not genre:
        genre = memory.preferred_genre(memory_records)
        used_memory = bool(genre)
    genre = genre or "pop"
    question = {"instruction": NEXT_INSTRUCTION.format(genre=genre),
                "input": f"genre: {genre}; section: verse; key: {key}; difficulty: beginner; "
                         f"progression_so_far: {' '.join(so_far)}", "output": ""}
    pred = (model.next_chord(question) or "").strip()
    why = None
    if not tf.CHORD_PARTS_RE.match(pred):
        why = "no readable chord"
    else:
        problems = m21g.check_progression([pred], key)
        why = problems[0]["check"] if problems else None
    status, source = ("ok", "model") if not why else ("safe_default", "fallback")
    if why:
        chords = tf.key_chord_names(key, tf.KEY_CHORDS)
        dominant = next(c for c in chords if tf.chord_numeral(c, key, seventh=False) in ("V", "v"))
        pred = dominant if so_far[-1] == chords[0] else chords[0]
    num, _, job, group, _ = tf.role(pred, key)
    job = tf.strip_outside(job) if group == "outside" else job
    text = f"After {' – '.join(so_far)}, a good next chord is {pred}. In {key}, {pred} is {num}: {job}.{note}"
    prog = so_far + [pred]
    report = {"next_chord": {"source": source, "rejected": [why] if why else [], "genre": genre,
                             "genre_from_memory": used_memory},
              "checks": ["chord parse (Music21)", "allowed guitar chord dictionary",
                         "beginner diatonic profile (Music21)"], "explanation_source": "rule engine"}
    return {"status": status, "key": key, "genre": genre, "progression": prog,
            "roman_numerals": m21g.roman_numerals(prog, key), "explanation": text, "text": text,
            "display": pred, "related": list(dict.fromkeys(c for c in so_far if c != pred)),
            "report": report, "memory_filled": used_memory}


def do_note(req, saved, **_):
    if saved:
        text = "Got it. I will remember this for our session: " + " ".join(r["content"] for r in saved)
    else:
        text = "Thanks! Ask me for a chord, a progression in a key, or an explanation of chords you play."
    return {"status": "ok", "progression": [], "roman_numerals": [], "explanation": text, "text": text,
            "report": {"source": "session memory"}}


def do_help(req, **_):
    text = HELP_TEXT
    if req.unsupported:
        text = (f"{', '.join(dict.fromkeys(req.unsupported))} is outside the beginner chords I check (major, minor, "
                f"7, m7, maj7 and a few slash chords).\n\n" + HELP_TEXT)
    return {"status": "ok", "progression": [], "roman_numerals": [], "explanation": text, "text": text,
            "report": {"source": "fixed text"}}


HANDLERS = {"chord_lookup": do_lookup, "progression_generation": do_generation,
            "progression_explanation": do_explanation, "next_chord": do_next_chord, "concept": do_concept,
            "learner_note": do_note, "help": do_help}


def answer(body, engine, memory):
    """body: schemas.GenerateRequest (already validated). Returns the GenerateResponse fields."""
    t0 = time.perf_counter()
    sid = body.session_id or new_session_id()
    turn = memory.add_turn(sid, "user", body.user_prompt)
    last = memory.state(sid)["last"]

    t = time.perf_counter()
    saved = memory.note_statements(sid, body.user_prompt, turn)
    write_ms = (time.perf_counter() - t) * 1000
    t = time.perf_counter()
    records = memory.retrieve(sid, body.user_prompt)
    read_ms = (time.perf_counter() - t) * 1000
    context = memory.context_block(records) if settings.MEMORY_IN_PROMPT else ""

    req = read_request(body.user_prompt, last, body.task_type, body.key, body.genre)
    if req.intent == "chord_lookup" and not req.chords:
        req.intent = "help"
    if req.intent in ("progression_explanation", "next_chord") and not req.chords and req.explanation_type != "numeral":
        req.intent = "help"
    if req.intent == "progression_explanation" and len(req.chords) < 2 and req.explanation_type != "numeral":
        req.intent = "chord_lookup" if req.chords else "help"
    model = Guarded(engine, context)
    t = time.perf_counter()
    out = HANDLERS[req.intent](req, model=model, memory_records=records, memory=memory, saved=saved)
    model_ms = (time.perf_counter() - t) * 1000

    intent = out.get("intent", req.intent)
    prog = out["progression"]
    report = dict(out.get("report", {}), key_source=req.key_source)
    if model.error:
        report["model_error"] = model.error
    memory_used = bool(records and context and model.calls) or bool(out.get("memory_filled")) or \
        req.key_source == "memory"
    display = out.get("display") or (prog[0] if prog else None)
    related = out.get("related") if "related" in out else list(dict.fromkeys(c for c in prog if c != display))

    text = friendly.compose(intent, out, req, saved, body.user_prompt, memory.state(sid))
    t = time.perf_counter()
    progression_answer = intent in ("progression_generation", "progression_explanation", "next_chord")
    memory.add_turn(sid, "assistant", text,
                    answer={"key": out.get("key"), "progression": prog} if progression_answer and prog else None)
    memory.compress_if_needed(sid)
    write_ms += (time.perf_counter() - t) * 1000
    log.info("generate intent=%s status=%s model_calls=%d ms=%.0f", intent, out["status"], model.calls,
             (time.perf_counter() - t0) * 1000)
    return {"status": out["status"], "intent": intent, "key": out.get("key", req.key),
            "genre": out.get("genre", req.genre), "progression": prog, "roman_numerals": out["roman_numerals"],
            "explanation": out["explanation"], "chord_shapes": shapes_of(prog + (related or [])),
            "validation_report": report, "retry_count": out.get("retry_count", 0),
            "safe_default_triggered": out["status"] == "safe_default", "memory_used": memory_used,
            "session_id": sid, "model": engine.name if model.calls else "none", "text": text,
            "displayChord": display, "relatedChords": related or [],
            "timings_ms": {"total": round((time.perf_counter() - t0) * 1000, 1), "model": round(model_ms, 1),
                           "memory_read": round(read_ms, 2), "memory_write": round(write_ms, 2)}}
