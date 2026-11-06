"""One answer of POST /api/generate: read the request, run the part it needs, check the result, build the response.

The model writes every answer (2026-11-06). Its words come from FretBot's teacher prompt (engine.TEACHER_PROMPT), in
reply to the learner's own message, with the computed facts of the chords (or of the key) in the question; the
checker (rule engine + Music21) reads every claim, 3 tries, then the rule engine's explanation as the last resort.
  progression_generation   app_pipeline.answer_questions: the evaluated two-step pipeline; the chord-list step keeps
                           the training prompt, the explanation step is the teacher's
  progression_explanation  the teacher explains the learner's progression
  next_chord               the Stage 1 next-chord question (JSON up to the chord, greedy, as in the next-chord test);
                           Music21 + the dictionary check the chord; then the teacher explains it
  chord_lookup / concept   the teacher answers about one chord ("Show me C", "What is an A minor?") or a music word
  learner_note / help      the teacher replies (a statement about the learner is also saved to session memory)
Every model call gets the session's "Relevant learner context" block in its system prompt (settings.MEMORY_IN_PROMPT).
A model error (for example out of GPU memory) never reaches the learner: the answer falls back to the Safe Default
and the validation report names the error.
"""

import json
import logging
import time

import settings  # noqa: F401  (puts model_code/ on the import path first)

import app_pipeline as ap
import guitar_chords as gc
import music21_guard as m21g
import theory_facts as tf
from engine import TEACHER_PROMPT
from intent import find_key, infer_key, numerals_to_chords, read_request
from memory import new_session_id

log = logging.getLogger("chordlogic")

GENERATION_INSTRUCTION = "Give me a beginner chord progression in {key} and explain it."  # a training wording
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

    def _call(self, fn, *args, **kwargs):
        if self.error:
            return ""
        self.calls += 1
        try:
            return fn(*args, self.context, **kwargs)
        except Exception as e:  # noqa: BLE001  (an OOM or any model failure must not reach the learner)
            self.error = type(e).__name__
            log.exception("model call failed")
            return ""

    def progression(self, question, prefix):
        return self._call(self.engine.progression, question, prefix)

    def explanation(self, question, system=None):
        # the teacher's answers are plain text: with the teacher prompt the model otherwise wraps them in JSON
        return self._call(self.engine.explanation, question, system=system, plain_text=system is not None)

    def next_chord(self, question):
        return self._call(self.engine.next_chord, question)


# ---- the intents -------------------------------------------------------------------------------------------

def chord_key(chord):
    """The key a single chord is home in: C -> C major, Am -> A minor, G7 -> G major."""
    root, q, _ = tf.CHORD_PARTS_RE.match(chord).groups()
    return f"{root} {'minor' if q in ('m', 'm7') else 'major'}"


def answer_in_words(req, model, user_text, key, chords=None, extra=""):
    """The model's teacher answer to the learner's own message, with the facts of `chords` (or of the key) in the
    question, checked like every explanation. Returns the handler result without the progression fields."""
    instruction = user_text + (f"\n\n{extra}" if extra else "")
    text, report, retries, status = explain(model, key, chords, instruction)
    return {"status": status, "key": key, "explanation": text, "text": text, "retry_count": retries,
            "report": report}


def do_lookup(req, model, user_text, **_):
    chord = req.chords[0]
    out = answer_in_words(req, model, user_text, chord_key(chord), [chord])
    return dict(out, progression=[chord], roman_numerals=[], related=related_chords(chord), key=None)


def do_generation(req, model, memory_records, user_text, **_):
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
        # the teacher answers the learner's own message; the checker still reads the question's facts
        return [model.explanation(dict(q, instruction=user_text), system=TEACHER_PROMPT) for q in questions]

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
    """The pipeline's explanation step, written by the model as FretBot's teacher (TEACHER_PROMPT), for the chords
    `prog` (or, with no chords, the key's own chords as facts). Returns (explanation, report, retries, status)."""
    facts_of = f"key: {key}; progression: {' - '.join(prog)}" if prog else f"key: {key}; difficulty: beginner"
    question = {"instruction": instruction, "input": tf.add_facts(facts_of), "output": ""}
    prog = prog or ap.fallback_progression(key)
    rejected, text = [], None
    for _ in range(ap.MAX_TRIES):
        candidate = model.explanation(question, system=TEACHER_PROMPT)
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


def do_explanation(req, model, user_text, **_):
    prog = req.chords[:MAX_EXPLAIN_CHORDS]
    key, note = req.key, ""
    kind = req.explanation_type
    if kind == "numeral":
        chord = (numerals_to_chords(req.numeral, key) or [None])[0]
        if len(prog) < 2:
            prog = ap.fallback_progression(key)
        if chord and chord not in prog:
            prog = prog + [chord]
    if not key:
        key, req.key_source = infer_key(prog), "inferred"
        note = f"\n\n(You did not name a key, so I read these chords in {key}.)"
    if kind == "role" and req.focus not in prog:
        kind = "function"
    text, report, retries, status = explain(model, key, prog, user_text)
    report["question_type"] = kind
    nums = m21g.roman_numerals(prog, key)
    return {"status": status, "key": key, "progression": prog, "roman_numerals": nums, "explanation": text,
            "text": f"{numerals_text(prog, nums)} in {key}.\n\n{text}{note}", "note": note, "retry_count": retries,
            "report": report}


def do_concept(req, model, user_text, **_):
    """"What is an A minor?", "What does home mean?": the model answers, with the chord's (or the key's) facts."""
    if req.subject:
        key = req.subject_key or chord_key(req.subject)
        out = answer_in_words(req, model, user_text, key, [req.subject])
        return dict(out, progression=[req.subject], roman_numerals=[], related=related_chords(req.subject))
    out = answer_in_words(req, model, user_text, req.key or "C major")
    return dict(out, progression=[], roman_numerals=[], related=[])


def do_next_chord(req, model, memory_records, memory, user_text, **_):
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
    prog = so_far + [pred]
    # the model also explains the chord it chose, as FretBot's teacher, with the facts of the whole progression
    text, expl_report, retries, expl_status = explain(
        model, key, prog, f"{user_text}\n\nThe next chord is {pred}. Explain why it fits after {' - '.join(so_far)}.")
    report = {"next_chord": {"source": source, "rejected": [why] if why else [], "genre": genre,
                             "genre_from_memory": used_memory},
              "checks": ["chord parse (Music21)", "allowed guitar chord dictionary",
                         "beginner diatonic profile (Music21)"], **expl_report}
    return {"status": status if expl_status == "ok" else expl_status, "key": key, "genre": genre,
            "progression": prog, "roman_numerals": m21g.roman_numerals(prog, key), "explanation": text,
            "text": text, "note": note, "display": pred, "retry_count": retries,
            "related": list(dict.fromkeys(c for c in so_far if c != pred)), "report": report,
            "memory_filled": used_memory}


def do_note(req, model, user_text, **_):
    """The learner said something about themselves (already saved to memory): the model answers as the teacher."""
    out = answer_in_words(req, model, user_text, req.key or "C major")
    return dict(out, progression=[], roman_numerals=[], related=[])


def do_help(req, model, user_text, **_):
    extra = ""
    if req.unsupported:
        extra = (f"{', '.join(dict.fromkeys(req.unsupported))} is not one of the beginner chords in the facts; "
                 f"suggest an easier chord from the facts instead.")
    out = answer_in_words(req, model, user_text, req.key or "C major", extra=extra)
    return dict(out, progression=[], roman_numerals=[], related=[])


def compose_text(intent, out):
    """The chat text: the chords (for a progression answer), then the model's checked answer."""
    prog, nums, note = out.get("progression") or [], out.get("roman_numerals") or [], out.get("note", "")
    if intent in ("progression_generation", "progression_explanation", "next_chord") and prog:
        head = f"Chords: {numerals_text(prog, nums)}"
        if (out.get("report") or {}).get("progression", {}).get("source") == "fallback":
            head += ("\n(The model's own chord ideas did not pass the music-theory checks, so these are a common "
                     "progression in this key.)")
        return f"{head}\n\n{out['explanation']}{note}"
    return out["explanation"] + note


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
    out = HANDLERS[req.intent](req, model=model, memory_records=records, memory=memory, saved=saved,
                               user_text=body.user_prompt)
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

    text = compose_text(intent, out)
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
