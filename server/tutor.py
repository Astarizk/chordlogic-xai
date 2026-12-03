"""One answer of POST /api/generate: read the request, run the part it needs, check the result, build the response.

The model writes the answers about progressions. Its words come from FretBot's teacher prompt (engine.TEACHER_PROMPT),
in reply to the learner's own message, with the computed facts of the chords in the question; the checker (rule engine +
Music21, plus live_problems below) reads every claim, 3 tries, then the rule engine's explanation as the last resort. A
sentence whose only problem is a wrong barre or capo tip is dropped instead of costing a retry (drop_wrong_tips()). The
program writes the rest with no model call, including FretBot's opening and closing around the model's answer (opening(),
closing()), which use only computed facts; the "explanation" field stays the model's alone.
  progression_generation   app_pipeline.answer_questions: the evaluated two-step pipeline; the chord-list step keeps
                           the training prompt, the explanation step is the teacher's. With named chords it is
                           generate_around(): the model must use them, or the program builds a progression around them.
                           Seventh chords become plain chords before the checks (plain_chords()), and a mood the learner
                           names gets one sentence from the program (use_asked_mood())
  progression_explanation  the teacher explains the learner's progression
  next_chord               the Stage 1 next-chord question (JSON up to the chord, greedy, as in the next-chord test);
                           Music21 + the dictionary check the chord; then the teacher explains it
  concept                  the term's fixed answer from glossary.py; no model. "What is a G chord?" comes from the
                           dictionary and Music21
  chord_lookup             the shape, or a list of chords, from the guitar dictionary, in fixed text; no model. A
                           chord list question ("what are the hard chords?") gets the list from the chord library
                           and a short checked note from the model on top (with_list_note)
  learner_note             a fixed reply (the statement is saved to session memory); no model
  help / out_of_scope      a fixed reply with example questions; no model
Every model call gets the session's "Relevant learner context" block in its system prompt (settings.MEMORY_IN_PROMPT).
A model error (for example out of GPU memory) never reaches the learner: the answer falls back to the Safe Default
and the validation report names the error.
"""

import json
import logging
import re
import time

import settings  # noqa: F401  (puts model_code/ on the import path first)

import app_pipeline as ap
import chord_levels as cl
import chord_library
import guitar_chords as gc
import music21_guard as m21g
import theory_facts as tf
from engine import TEACHER_PROMPT
from glossary import GLOSSARY, suggestions_for
from intent import (MOOD_WORDS, find_key, infer_key, is_pure_greeting, misspelled_music_words, numerals_to_chords,
                    read_request, without_long_quotes)
from memory import new_session_id

log = logging.getLogger("chordlogic")

GENERATION_INSTRUCTION = "Give me a beginner chord progression in {key} and explain it."  # a training wording
NEXT_INSTRUCTION = "Predict the next chord in this beginner {genre} chord progression for acoustic guitar."
CHECKS = ["json schema (Pydantic)", "chord parse (Music21)", "allowed guitar chord dictionary",
          "beginner diatonic profile (Music21)", "Roman numerals (Music21)", "rule-engine checker (theory_facts)"]
MAX_EXPLAIN_CHORDS = 12
EXAMPLE_QUESTIONS = ("- Show me a G chord\n"
                     "- Give me a beginner chord progression in G major\n"
                     "- Explain G D Em C in G major\n"
                     "- What comes after G D Em?")
WELCOME_TEXT = ("Hi! I'm FretBot, your guitar buddy. I'm here to help you learn acoustic guitar chords, one small step "
                f"at a time. Here are some things you can ask me:\n\n{EXAMPLE_QUESTIONS}")
OUT_OF_SCOPE_TEXT = ("Sorry, that's outside what I can help with. I'm FretBot, and I only know about guitar chords and "
                     f"beginner music theory. Here are some things you can ask me:\n\n{EXAMPLE_QUESTIONS}")
NOT_SURE_TEXT = "I'm not sure what you mean. Did you mean:"
MAX_GUESSES = 3
DEFAULT_GUESSES = ("What are the easiest beginner chords?", "Give me a beginner chord progression in G major",
                   "How do I start learning guitar?")
GUESSES_BY_WORD = {
    "guitar": ["How do I start learning guitar?", "What are the easiest beginner chords?"],
    "learn": ["How do I start learning guitar?"], "chord": ["What is a chord?", "What are the easiest beginner chords?"],
    "chords": ["What is a chord?", "What are the easiest beginner chords?"],
    "progression": ["What is a chord progression?", "Give me a beginner chord progression in G major"],
    "progressions": ["What is a chord progression?", "Give me a beginner chord progression in G major"],
    "barre": ["What is a barre chord?", "Show me examples of barre chords"],
    "song": ["What is a chord progression?", "Give me a beginner chord progression in G major"],
    "tune": ["How do I start learning guitar?"], "tuning": ["How do I start learning guitar?"],
    "finger": ["What is a barre chord?", "What are the easiest beginner chords?"],
    "fingers": ["What is a barre chord?", "What are the easiest beginner chords?"],
    "note": ["What is a scale?"], "notes": ["What is a scale?"], "theory": ["What are Roman numerals?", "What is a key?"],
    "numeral": ["What are Roman numerals?"], "numerals": ["What are Roman numerals?"],
    "major": ["What is the difference between major and minor chords?"],
    "minor": ["What is the difference between major and minor chords?"],
}
CONFUSED_TEXT = ("No problem, let's slow down. Tell me the chord or the word you'd like me to explain, for example "
                 "\"What does home chord mean?\" or \"Show me an Em chord\".")
START_TEXT = ("Great, welcome! Here's a simple way to start:\n\n"
              "1. Tune your guitar first. A free tuner app makes this easy.\n"
              "2. Learn two easy chords: Em and Am. Em uses just two fingers.\n"
              "3. Switch slowly between them for a few minutes every day. Slow and clean beats fast and messy.\n"
              "4. When that feels good, add C, G and D.\n\n"
              "Want to begin? Ask me \"Show me an Em chord\" and I'll light it up on the fretboard.")
# Chord lists for "show me examples of barre chords"; every shape comes from the dictionary.
CHORD_GROUPS = {
    "barre": (["F", "Bm", "F#m", "Bb", "Cm"], "barre chords, where one finger presses more than one string",
              "Barre chords take practice, so start with the easy F and go slowly."),
    "easy": (["Em", "Am", "C", "G", "D"], "the easiest chords to start with. They are all open chords",
             "Start with Em and Am, then add the others one at a time."),
    "minor": (["Am", "Em", "Dm", "Bm", "F#m"], "minor chords, which sound softer and a little sad",
              "Start with Am and Em. They are open chords, so they are the easiest."),
    "major": (["C", "G", "D", "A", "E", "F"], "major chords, which sound bright and happy",
              "Start with G and D, then add the others one at a time."),
    "seventh": (["G7", "C7", "D7", "A7", "E7", "B7"], "seventh chords, which sound a bit bluesy",
                "Start with E7 and A7. They are open chords with an easy feel."),
}
FAMOUS_PATTERNS = {("I", "V", "vi", "IV"): "one of the most popular progressions in pop music",
                   ("I", "vi", "IV", "V"): "a classic progression from 1950s pop songs",
                   ("I", "IV", "V"): "one of the most common progressions in rock and country"}
# Shape claims theory_facts.check() does not read. They live here, on the live chat routes, because theory_facts.py is
# the checker behind the paper's measured results and must stay as it was.
_BARRE_CLAIM_RE = re.compile(rf"\bbarre chords?(?:\s+(?:like|such as))?\s+({tf.CHORD})(?![A-Za-z0-9#/])"
                             rf"|(?<![A-Za-z0-9#/])({tf.CHORD}) (?:is|are) (?:also )?an? (?:\w+ )?barre chord")
_INTERNAL_NAME_RE = re.compile(r"chordonomicon|mf[- ]?skills|jsonl|\bdataset\b|training data|rule[- ]engine|theory_facts|"
                               r"\bllama\b|\blora\b", re.I)
_THIS_SONG_RE = re.compile(r"\bin this song\b", re.I)
_BASS_RE = re.compile(r"\bbass note\b|\bin the bass\b|\bon the bottom\b|\bslash chord", re.I)
_NEGATED_RE = re.compile(r"\b(?:no|not|without|never|none|neither|don'?t|doesn'?t|isn'?t|aren'?t|won'?t)\b", re.I)
_CAPO_FACT_RE = re.compile(r"\bcapos? (?:is|lets|raises|allows|clamps)\b", re.I)
_ASKS_ROLE_RE = re.compile(r"\bdo(?:es)?\b.*\bdo\b|\bwhat(?:'s| is) it for\b|\bjob\b|\bpurpose\b|\brole\b", re.I)
_ASKS_SEVENTHS_RE = re.compile(r"\bsevenths?\b|\b7ths?\b|\b7 chords?\b|\b(?:maj|min|m)7\b", re.I)
# The model's own sentence about the mood of the whole progression: a mood word and a word about the whole.
_MOOD_CLAIM_RE = re.compile(r"\b(?:wistful|longing|bright|lively|hopeful|calm|tense|dark|sad|happy|mournful|melanchol\w*|"
                            r"sorrowful|uplifting|cheerful|joyful|moody|nostalgic|gloomy|peaceful|dreamy)\b", re.I)
_WHOLE_RE = re.compile(r"\b(?:overall|result|combination|effect|together|progression|mood|tends?|come across)\b", re.I)
_TIP_PROBLEMS = {"barre_tip", "capo_tip", "guitar_shape"}
MIN_SENTENCES_LEFT = 2


# ---- chord names and shapes ------------------------------------------------------------------------------

def chord_name(chord):
    root, q, bass = tf.CHORD_PARTS_RE.match(chord).groups()
    words = {"": "major", "m": "minor", "7": "dominant 7th", "m7": "minor 7th", "maj7": "major 7th"}[q or ""]
    return f"{root} {words}" + (f" with {bass} in the bass" if bass else "")


def shape_entry(chord):
    """The dictionary shape plus the barre the fretboard view draws (string 0 = low E), and the chord's level
    (chord_levels.py)."""
    s = gc.shape(chord)
    on = [i for i, f in enumerate(s["frets"]) if f == s["base_fret"] and f > 0]
    barres = ([{"fret": s["base_fret"], "fromString": on[0], "toString": on[-1], "finger": 1}]
              if s["type"] == "barre" and len(on) > 1 else [])
    level = cl.level_info(chord)
    return {"name": chord_name(chord), **s, "barres": barres, "level": level["level"], "level_label": level["label"],
            "level_why": level["why"]}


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

    def __init__(self, engine, context, on_event=None):
        self.engine, self.context, self.error = engine, context, None
        self.calls = 0
        # on_event (the stream endpoint): the first explanation is sent as a draft while the model writes it. A
        # later try only sends "retry", so the learner sees that FretBot is checking another answer.
        self.on_event, self.explanations = on_event, 0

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

    def explanation(self, question, system=None, max_tokens=None):
        # the teacher's answers are plain text: with the teacher prompt the model otherwise wraps them in JSON
        extra = {}
        if self.on_event and settings.STREAM_DRAFTS:
            self.explanations += 1
            if self.explanations == 1:
                extra["on_text"] = lambda text: self.on_event({"type": "draft", "text": text})
            elif self.explanations == 2:
                self.on_event({"type": "retry"})
        if max_tokens:
            extra["max_tokens"] = max_tokens
        return self._call(self.engine.explanation, question, system=system, plain_text=system is not None, **extra)

    def next_chord(self, question):
        return self._call(self.engine.next_chord, question)


# ---- the intents -------------------------------------------------------------------------------------------

def chord_key(chord):
    """The key a single chord is home in: C -> C major, Am -> A minor, G7 -> G major."""
    root, q, _ = tf.CHORD_PARTS_RE.match(chord).groups()
    return f"{root} {'minor' if q in ('m', 'm7') else 'major'}"


def shape_problems(text, prog):
    """Wrong shape claims the rule engine does not read: "No barre chords are needed" when the progression has one, and
    "the barre chord D" or "D is a barre chord" when D is an open shape. No chords: nothing to compare with."""
    problems = []
    if tf.ALL_OPEN_RE.search(text):
        problems += [{"type": "guitar_shape", "chord": c, "said": "open", "truth": "barre", "clause": ""}
                     for c in dict.fromkeys(prog) if "/" not in c and c not in tf.OPEN_SHAPES]
    for m in _BARRE_CLAIM_RE.finditer(text):
        chord = m.group(1) or m.group(2)
        if chord in tf.OPEN_SHAPES:
            problems.append({"type": "guitar_shape", "chord": chord, "said": "barre", "truth": "open", "clause": ""})
    return problems


def live_problems(text, prog):
    """Everything the live routes reject on top of the paper's checker. prog: the chords the answer is about."""
    def problem(kind, said):
        return {"type": kind, "chord": None, "said": said, "truth": "", "clause": ""}

    problems = shape_problems(text, prog)
    if _INTERNAL_NAME_RE.search(text):
        problems.append(problem("internal_name", _INTERNAL_NAME_RE.search(text).group(0)))
    if _THIS_SONG_RE.search(text):
        problems.append(problem("in_this_song", "in this song"))
    if _BASS_RE.search(text) and not any("/" in c for c in prog):
        problems.append(problem("bass_claim", _BASS_RE.search(text).group(0)))
    if prog and all(gc.shape(c) and gc.shape(c)["type"] == "open" for c in prog):
        if suggests(text, r"\bbarres?\b"):
            problems.append(problem("barre_tip", "barre, with only open chords"))
        if suggests(text, r"\bcapos?\b", _CAPO_FACT_RE):
            problems.append(problem("capo_tip", "capo, with only open chords"))
    return problems


def suggests(text, word, true_statement=None):
    """True if a sentence tells the learner to use the word. "You don't need a barre" and "A capo raises the pitch" are
    true, so they pass; "then work on playing it with a barre" does not."""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        found = re.search(word, sentence, re.I)
        if not found or _NEGATED_RE.search(sentence[:found.start()]):
            continue
        if not (true_statement and true_statement.search(sentence)):
            return True
    return False


def log_rejected_try(kinds, text):
    """The start and end of the model's rejected answer, so a Safe Default can be explained from the log. A wrong tip
    usually comes last, so the end matters most."""
    text = " ".join(text.split())
    shown = text if len(text) <= 400 else f"{text[:160]} ... {text[-240:]}"
    log.info("rejected try %s: %s", kinds, shown)


def all_problems(text, question_input, key, prog):
    return ap.explanation_problems(text, question_input, key) + live_problems(text, prog)


def drop_wrong_tips(text, question_input, key, prog):
    """Removes a sentence whose only problem is a wrong barre or capo tip, so one bad tip does not cost a whole new
    answer. Returns (text, dropped). The rest must pass every check and still explain something (at least
    MIN_SENTENCES_LEFT sentences); otherwise the answer comes back unchanged and is rejected as before."""
    keep, dropped = [], []
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        kinds = {p.get("type", p.get("check")) for p in all_problems(sentence, question_input, key, prog)}
        if kinds and kinds <= _TIP_PROBLEMS:
            dropped.append(sentence)
        else:
            keep.append(sentence)
    remaining = " ".join(keep)
    if not dropped or len(keep) < MIN_SENTENCES_LEFT or all_problems(remaining, question_input, key, prog):
        return text, []
    for sentence in dropped:
        log.info("dropped sentence: %s", sentence)
    return remaining, dropped


def spell_frets(frets):
    return " ".join("x" if f < 0 else str(f) for f in frets)


def lookup_text(chord):
    """The chord's shape in plain words, from the guitar dictionary: correct by construction, no model."""
    s = gc.shape(chord)
    if chord in gc.EASIER:
        kind = (f"This is the easy {chord}, a good first version for beginners. Your first finger lies across the two "
                "thinnest strings at fret 1.")
    elif s["type"] == "open":
        kind = "It's an open chord, so some strings ring without a finger on them."
    else:
        kind = "It's a barre chord, so one finger presses more than one string."
    parts = [f"Here is {chord} ({chord_name(chord)}). {kind}",
             f"From the thickest string to the thinnest, play: {spell_frets(s['frets'])}\n"
             "(x = don't play that string, 0 = play it open, a number = the fret to press)"]
    if chord in gc.FULL_SHAPES:
        parts.append(f"When this feels easy, try the full barre {chord}: {spell_frets(gc.FULL_SHAPES[chord]['frets'])}")
    next_step = "Tip: play one string at a time and check that each note rings clearly."
    related = related_chords(chord)
    if related:
        next_step += f" When you're ready, try it with {ap._join(related)}."
    return "\n\n".join(parts + [next_step])


def fixed_reply(text, report):
    return {"status": "ok", "explanation": text, "text": text, "progression": [], "roman_numerals": [], "related": [],
            "retry_count": 0, "report": report}


def chord_group_text(group):
    chords, about, tip = CHORD_GROUPS[group]
    lines = [f"- {c}{' (the easy version)' if c in gc.EASIER else ''}: {spell_frets(gc.shape(c)['frets'])}" for c in chords]
    return (f"Here are some {about}:\n\n" + "\n".join(lines) + "\n\n"
            "(from the thickest string to the thinnest: x = don't play that string, 0 = play it open, a number = the "
            f"fret to press)\n\nTip: {tip} Tap a chord below, or ask me \"Show me {chords[0]}\" to see it on the "
            "fretboard.")


LIST_TYPES = (("", "major"), ("m", "minor"), ("7", "7th"), ("m7", "m7"), ("maj7", "maj7"))
LEVEL_ABOUT = {1: "the first open chords to learn",
               2: "open chords with an extra note or a different bass note, and the easy F",
               3: "barre chords, where one finger presses several strings"}


TYPE_NAMES = dict(LIST_TYPES, slash="slash")


def chord_matches(chord, flt):
    """True if the chord fits the chord list filters (intent.find_chord_list): level, type and shape."""
    root, q, bass = tf.CHORD_PARTS_RE.match(chord).groups()
    kind = "slash" if bass else (q or "")
    return ((flt.get("level") is None or cl.chord_level(chord) == flt["level"])
            and (flt.get("type") is None or kind == flt["type"])
            and (flt.get("shape") is None or gc.shape(chord)["type"] == flt["shape"]))


def filter_name(flt):
    """The filters in words: "Level 3 · Early-intermediate barre minor chords"."""
    words = [f"Level {flt['level']} · {cl.LABELS[flt['level']]}"] if flt.get("level") else []
    if flt.get("shape"):
        words.append(flt["shape"])
    if flt.get("type") is not None:
        words.append(TYPE_NAMES[flt["type"]])
    return " ".join(words + ["chords"])


def grouped_text(chords):
    """The chords grouped by level and then by type, with what each level means."""
    parts = []
    for level in (1, 2, 3):
        at_level = [c for c in chords if cl.chord_level(c) == level]
        if not at_level:
            continue
        lines = []
        for q, label in LIST_TYPES:
            found = [c for c in at_level if "/" not in c and (tf.CHORD_PARTS_RE.match(c).group(2) or "") == q]
            if found:
                lines.append(f"- {label}: {', '.join(found)}")
        slash = [c for c in at_level if "/" in c]
        if slash:
            lines.append(f"- slash chords: {', '.join(slash)}")
        parts.append(f"Level {level} · {cl.LABELS[level]} ({len(at_level)} chords): {LEVEL_ABOUT[level]}\n"
                     + "\n".join(lines))
    return parts


def chord_list_text(chords, flt):
    """The answer to a chord list question, made from the chord library (chord_library.py)."""
    if not any(flt.get(k) is not None for k in ("level", "type", "shape")):
        first = (f"Here are all {len(chords)} chords I can show you, from easiest to hardest. (Sharps and flats have "
                 "two names, like C# and Db. You can ask with either one.)")
    else:
        first = f"Here are the {filter_name(flt)} I can show you ({len(chords)}):"
    parts = [first, *grouped_text(chords)]
    if flt.get("shape") == "barre" and "F" in chords:
        parts.append("F is a barre chord too, but I show its easy small version first, so it is Level 2.")
    # a well-known chord from the list for the example question ("Show me Bm" reads better than "Show me C#")
    example = next((c for c in ("Am", "C", "G", "Bm", "F", "G7", "Am7", "Cmaj7", "D/F#") if c in chords), chords[0])
    parts.append(f"Tip: {'start with Level 1. ' if len({cl.chord_level(c) for c in chords}) > 1 else ''}Tap a chord "
                 f"below, use the chord library under the fretboard, or ask me \"Show me {example}\" to see a chord "
                 "on the fretboard.")
    return "\n\n".join(parts)


def key_chords_text(key, chords, flt):
    """The chords of one key, with their numerals and levels."""
    nums = m21g.roman_numerals(chords, key)
    lines = [f"- {c} ({n}): Level {cl.chord_level(c)} · {cl.LABELS[cl.chord_level(c)]}" for c, n in zip(chords, nums)]
    filtered = any(flt.get(k) is not None for k in ("level", "type", "shape"))
    head = (f"Here are the {filter_name(flt)} in the key of {key}:" if filtered
            else f"Here are the chords in the key of {key}:")
    home = tf.key_chord_names(key, tf.KEY_CHORDS)[0]
    return (head + "\n\n" + "\n".join(lines) + "\n\n"
            f"{home} is the home chord (I). I left out the diminished chord of the key, because it is not one of my "
            f"beginner chords.\n\nTip: tap a chord below to see it, or ask me \"Give me a progression in {key}\" to "
            "hear how they work together.")


# ---- the model's short note on a chord list -----------------------------------------------------------------
# The list itself always comes from the chord library. The fine-tuned model only writes a short note on top of it
# (why these chords are at this level, which to learn first, a practice tip). The note is checked; it never changes
# the list.

LIST_NOTE_MAX_TOKENS = 120  # about 3 or 4 short sentences, so it stays quick on the RX 6600
LIST_NOTE_TRIES = 2  # the first try and one retry
LIST_NOTE_INSTRUCTION = (
    'The learner asked: "{asked}". FretBot shows them the list of {what} below. Write 2 to 4 short sentences for a '
    "beginner: say why these chords are {why}, which one or two to learn first, and give one practice tip. Do not "
    "write out the whole list, it is shown after your note. Name only chords from the list, and talk only about "
    "these chords and how to practice them.")
# What the words mean, given to the model with the list so it does not have to guess
SHAPE_FACTS = ("open chord = some strings ring open, with no finger on them; barre chord = the first finger lies flat "
               "across several strings at one fret")
NOTE_NUMBER = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8,
               "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11}
_STRING_NAME_RE = re.compile(r"\b(?:low |high |thick |thin )?[A-G] strings?\b", re.I)  # "the low E string" is no chord
_OPEN_CLAIM_RE = re.compile(rf"(?<![A-Za-z0-9#/])({tf.CHORD}),? (?:is|are|which is) (?:also )?(?:an? (?:\w+ )?)?open\b")
# Things a note on a chord list has no facts for: a song, the mood of a progression, a capo tip, and wrong meanings
# of "barre" or "open chord" (seen in live tests: "a barre is ... a long, flat piece of metal").
_NOTE_OFF_TOPIC_RES = (("song", re.compile(r"\bsongs?\b", re.I)), ("mood", _MOOD_CLAIM_RE),
                       ("capo_tip", re.compile(r"\bcapos?\b", re.I)))
_BARRE_MEANING_RE = re.compile(r"\bbarre\b.*\b(?:metal|capo|piece of|bar of|open chord that)\b", re.I)
_OPEN_MEANING_RE = re.compile(r"\bopen chords?\b,? (?:which|that|means|are chords)", re.I)
_OPEN_TRUE_RE = re.compile(r"\bopen strings?\b|\bring|\bno fingers?\b|\bwithout (?:a |any )?fingers?\b", re.I)
# "the F and Dmaj7 barre chords": every chord named right before "barre chord(s)" must be a barre chord
_NAMED_BARRES_RE = re.compile(rf"(?<![A-Za-z0-9#/])((?:{tf.CHORD}(?:, | and | or ))*{tf.CHORD}) barre chords?" + r"\b")
# "the open shape of C#", "open Dm": the chord must have an open shape
_NAMED_OPEN_RE = re.compile(rf"\bopen (?:shape of |version of |chords? )?({tf.CHORD})(?![A-Za-z0-9#/])")
_ONLY_BARRE_RE = re.compile(r"\bthe only barre chord\b", re.I)
_LEVEL_CLAIM_RE = re.compile(rf"(?<![A-Za-z0-9#/])({tf.CHORD}) (?:is|are) (?:also )?(?:a |an |in )?(?:\w+ )?level (\d)",
                             re.I)


def same_chord_name(chord):
    """One name for both spellings of a chord: A#m and Bbm give the same answer. None if it is not a plain chord."""
    m = tf.CHORD_PARTS_RE.match(chord)
    if not m:
        return None
    root, q, bass = m.groups()
    return NOTE_NUMBER[root], q or "", NOTE_NUMBER[bass] if bass else None


def list_note_problems(text, chords, question_input, key):
    """Everything wrong in the model's note on a chord list: a chord that is not in the list (an invented chord or a
    chord from outside the filter), a wrong open or barre claim, a wrong level, and the usual live checks. With a
    key, the paper's checker and Music21 also read its numerals."""
    def problem(kind, chord, said):
        return {"type": kind, "chord": chord, "said": said, "truth": "", "clause": ""}

    allowed = {same_chord_name(c) for c in chords}
    # the root of a listed chord ("the B in Bm") and the article "A" may stand alone, as in the paper's checker
    roots = {re.match(r"[A-G][#b]?", c).group(0) for c in chords} | {"A"}
    if key:
        roots.add(key.split()[0])
    problems = []
    for name in dict.fromkeys(tf.CHORD_IN_PROSE_RE.findall(_STRING_NAME_RE.sub(" ", text))):
        if name not in roots and same_chord_name(name) not in allowed:
            problems.append(problem("chord_not_in_list", name, "named"))
    for m in _OPEN_CLAIM_RE.finditer(text):
        if gc.shape(m.group(1)) and gc.shape(m.group(1))["type"] != "open":
            problems.append(problem("guitar_shape", m.group(1), "open"))
    for m in _NAMED_BARRES_RE.finditer(text):
        for chord in re.findall(tf.CHORD, m.group(1)):
            if gc.shape(chord) and gc.shape(chord)["type"] == "open":
                problems.append(problem("guitar_shape", chord, "barre"))
    for m in _NAMED_OPEN_RE.finditer(text):
        if gc.shape(m.group(1)) and gc.shape(m.group(1))["type"] != "open":
            problems.append(problem("guitar_shape", m.group(1), "open"))
    if _ONLY_BARRE_RE.search(text) and sum(gc.shape(c)["type"] != "open" for c in chords) > 1:
        problems.append(problem("guitar_shape", None, "the only barre chord"))
    for m in _LEVEL_CLAIM_RE.finditer(text):
        if gc.shape(m.group(1)) and cl.chord_level(m.group(1)) != int(m.group(2)):
            problems.append(problem("chord_level", m.group(1), f"level {m.group(2)}"))
    if not key and re.search(r"\bprogressions?\b", text, re.I):  # a list has no order, so it is not a progression
        problems.append(problem("progression", None, "progression"))
    for kind, pattern in _NOTE_OFF_TOPIC_RES:
        if pattern.search(text):
            problems.append(problem(kind, None, pattern.search(text).group(0)))
    if _BARRE_MEANING_RE.search(text) or (_OPEN_MEANING_RE.search(text) and not _OPEN_TRUE_RE.search(text)):
        problems.append(problem("wrong_meaning", None, "barre or open chord"))
    problems += live_problems(text, chords)
    if key:
        problems += ap.explanation_problems(text, question_input, key)
    return problems


def list_note_question(chords, flt, user_text):
    """The question the model gets: the learner's words, the filter in words, and the exact chords with their level
    and shape, so every fact it needs is given."""
    what = filter_name(flt) if any(flt.get(k) is not None for k in ("level", "type", "shape")) else "all the chords"
    levels = sorted({cl.chord_level(c) for c in chords})
    why = (f"{cl.LABELS[levels[0]]} chords ({LEVEL_ABOUT[levels[0]]})" if len(levels) == 1
           else "grouped from easiest (Level 1) to hardest (Level 3)")
    by_level = "; ".join(f"level {lv} ({cl.LABELS[lv]}): {', '.join(c for c in chords if cl.chord_level(c) == lv)}"
                         for lv in levels)
    opens = [c for c in chords if gc.shape(c)["type"] == "open"]
    barres = [c for c in chords if gc.shape(c)["type"] != "open"]
    shapes = "; ".join(part for part in (f"open chords: {', '.join(opens)}" if opens else "",
                                         f"barre chords: {', '.join(barres)}" if barres else "") if part)
    facts = f"chord list: {what}" + (f" in {flt['key']}" if flt.get("key") else "")
    facts += f"; chords: {', '.join(chords)}; levels: {by_level}; {shapes}; {SHAPE_FACTS}"
    if flt.get("key"):
        # the key's facts (numerals), so the paper's checker can read any numeral the model writes
        facts += "; " + tf.add_facts(f"key: {flt['key']}; progression: {' - '.join(chords)}")
    instruction = LIST_NOTE_INSTRUCTION.format(asked=" ".join(user_text.split())[:200], what=what, why=why)
    return {"instruction": instruction, "input": facts, "output": ""}


def list_note(model, chords, flt, user_text):
    """The model's checked note on a chord list. Returns (note or "", report). A sentence with a problem is dropped;
    if fewer than MIN_SENTENCES_LEFT good sentences are left, the model gets one more try. After that, or if the model
    is offline, there is no note and the answer is the chord library's list alone."""
    question = list_note_question(chords, flt, user_text)
    key = flt.get("key")
    rejected, removed, note = [], [], ""
    for _ in range(LIST_NOTE_TRIES):
        candidate = model.explanation(question, system=TEACHER_PROMPT, max_tokens=LIST_NOTE_MAX_TOKENS).strip()
        if model.error:
            break
        if not candidate or candidate.startswith("{"):
            rejected.append(["no plain-text answer"])
            continue
        keep, dropped = [], []
        for sentence in re.split(r"(?<=[.!?])\s+", candidate):
            (dropped if list_note_problems(sentence, chords, question["input"], key) else keep).append(sentence)
        whole = " ".join(keep)
        if len(keep) >= MIN_SENTENCES_LEFT and not list_note_problems(whole, chords, question["input"], key):
            note, removed = whole, dropped
            break
        kinds = sorted({p.get("type", p.get("check")) for p in list_note_problems(candidate, chords, question["input"],
                                                                                    key)} or {"too short"})
        rejected.append(kinds)
        log_rejected_try(kinds, candidate)
    source = "model" if note else ("model_offline" if model.error else "fallback")
    report = {"source": source, "model_tries": len(rejected) + (source == "model"), "rejected": rejected,
              "checks": ["only chords from the list (chord library)", "open or barre shape (guitar dictionary)",
                         "chord level (chord_levels.py)", "live chat checks"]
              + (["rule-engine checker (theory_facts)", "Roman numerals (Music21)"] if key else [])}
    if removed:
        report["dropped_sentences"] = removed
        for sentence in removed:
            log.info("dropped sentence: %s", sentence)
    return note, report


def with_list_note(out, model, chords, flt, user_text):
    """Puts the model's checked note before the chord library's list. The list, the chords and the diagrams stay
    exactly as the library made them."""
    if model is None:
        return out
    note, note_report = list_note(model, chords, flt, user_text)
    out["report"] = dict(out["report"], explanation=note_report)
    if note_report["source"] == "model_offline":
        out["no_model"] = True  # the model did not answer, so the reply is labelled as the chord library only
    elif note_report["source"] == "fallback":
        out["status"] = "safe_default"
        out["retry_count"] = max(0, len(note_report["rejected"]) - 1)
    else:
        out["retry_count"] = note_report["model_tries"] - 1
    if note:
        out["text"] = f"{note}\n\n{out['text']}"
    return out


def do_chord_list(req, model=None, user_text=""):
    """A chord list question ("Show me all the chords", "what are the hard chords?", "all chords in G"). The list
    comes straight from the chord library; the fine-tuned model adds a short checked note on top (with_list_note).
    With no model (or the model offline) the answer is the list alone, labelled as the chord library."""
    flt = req.chord_filter or {}
    report = {"source": "chord library", "chord_group": "list", "chord_filter": flt}
    if flt.get("key"):
        key = flt["key"]
        chords = [c for c in tf.key_chord_names(key, tf.KEY_CHORDS) if gc.shape(c) and chord_matches(c, flt)]
        if chords:
            text = key_chords_text(key, chords, flt)
            out = {"status": "ok", "key": key, "explanation": text, "text": text, "progression": chords,
                   "roman_numerals": m21g.roman_numerals(chords, key), "related": chords[1:], "retry_count": 0,
                   "report": report}
            return with_list_note(out, model, chords, flt, user_text)
    else:
        # easiest first, so the first diagram is the one to learn first
        chords = sorted((c for c in chord_library.VOCABULARY if chord_matches(c, flt)), key=cl.chord_level)
    if not chords:
        where = f" in the key of {flt['key']}" if flt.get("key") else ""
        text = (f"I don't have any {filter_name(flt)}{where} in my chord library. Ask me \"Show me all the chords\" "
                "to see the 60 chords I can show you.")
        return dict(fixed_reply(text, report), suggestions=["Show me all the chords"])
    text = chord_list_text(chords, flt)
    # The chat draws up to 8 chords as diagrams. The full list is in the text and in the chord library.
    shown = chords[:8]
    out = {"status": "ok", "key": None, "explanation": text, "text": text, "progression": shown,
           "roman_numerals": [], "related": shown[1:], "retry_count": 0,
           # the text already gives each chord's level, so no level badge (it would name every chord again)
           "chord_level": None, "report": report}
    return with_list_note(out, model, chords, flt, user_text)


def do_lookup(req, model=None, user_text="", **_):
    if req.chord_group == "list":
        return do_chord_list(req, model, user_text)
    if req.chord_group:
        chords = CHORD_GROUPS[req.chord_group][0]
        text = chord_group_text(req.chord_group)
        return {"status": "ok", "key": None, "explanation": text, "text": text, "progression": chords,
                "roman_numerals": [], "related": chords[1:], "retry_count": 0,
                "report": {"source": "chord dictionary", "chord_group": req.chord_group}}
    chord = req.chords[0]
    text = lookup_text(chord)
    return {"status": "ok", "key": None, "explanation": text, "text": text, "progression": [chord],
            "roman_numerals": [], "related": related_chords(chord), "retry_count": 0,
            "report": {"source": "chord dictionary"}}


def build_around(key, required):
    """The Safe Default of a request with named chords: the home chord, those chords, and common chords of the key
    until the progression has 3 different chords."""
    prog = list(dict.fromkeys([tf.key_chord_names(key, tf.KEY_CHORDS)[0]] + required))
    for chord in ap.fallback_progression(key):
        if len(prog) < ap.MIN_DISTINCT and chord not in prog:
            prog.append(chord)
    return prog


def start_on(prog, chord):
    """"... that starts with Bm": turn the checked progression around so it starts on that chord. The chords and
    their order in the loop stay the same, so the checks still hold. A chord that is not in it changes nothing."""
    if not chord or chord not in prog:
        return prog
    i = prog.index(chord)
    return prog[i:] + prog[:i]


def generate_around(req, model, user_text, **rest):
    """"Give me a progression with D and E": the model tries to write one that uses the chords, under the same checks
    as any generated progression (3-8 chords, 3 different, in the key, in the dictionary). Chords that fit no one key
    cannot make a beginner progression, so the answer explains them instead and says so."""
    required, key, note = req.must_include, req.key, ""
    if not key:
        key, req.key_source = infer_key(required), "inferred"
    if ap.check_progression(build_around(key, required), key):
        req.chords, req.key, req.key_source = required, key, req.key_source
        out = do_explanation(req, model, user_text, **rest)
        extra = f"\n\n({ap._join(required)} can't all go in one beginner progression in {key}, so I explained them.)"
        return dict(out, intent="progression_explanation", note=out["note"] + extra)
    question = ap.app_question(key, f"Give me a beginner chord progression in {key} that uses {ap._join(required)} and "
                                    "explain it.")
    prog, rejected = None, []
    for _ in range(ap.MAX_TRIES):
        candidate = ap.read_progression(model.progression(question, ap.progression_prefix(key)))
        why = ap.check_progression(candidate, key)
        if not why and not set(required) <= set(candidate):
            why = f"missing {ap._join([c for c in required if c not in candidate])}"
        if not why:
            prog = candidate
            break
        rejected.append(why)
        if model.error:
            break
    source = "model" if prog else "fallback"
    prog = start_on(prog or build_around(key, required), req.starts_with)
    text, report, retries, status = explain(model, key, prog, user_text)
    status = status if source == "model" else "safe_default"
    retries += max(0, len(rejected) + (source == "model") - 1)
    report = dict(report, checks=CHECKS, progression={"source": source, "must_include": required, "rejected": rejected,
                                                      "model_tries": len(rejected) + (source == "model")})
    text, mood_note = use_asked_mood(req, key, prog, text, report)
    note = mood_note + note
    report["schema_errors"] = ap.schema_errors(ap.app_answer(key, prog, text, status, retries, report))
    return {"status": status, "key": key, "progression": prog, "roman_numerals": m21g.roman_numerals(prog, key),
            "explanation": text, "text": text, "note": note, "retry_count": retries, "report": report}


def plain_chords(prog):
    """Gmaj7 -> G, D7 -> D, Em7 -> Em, for a beginner. A chord with no plain shape in the dictionary stays as it is. Two
    neighbours that become the same chord are played as one."""
    out = []
    for chord in prog:
        parts = tf.CHORD_PARTS_RE.match(chord)
        plain = chord
        if parts and parts.group(2) in ("7", "maj7", "m7"):
            root, quality, bass = parts.groups()
            plain = root + ("m" if quality == "m7" else "") + (f"/{bass}" if bass else "")
            plain = plain if gc.shape(plain) else chord
        if not out or out[-1] != plain:
            out.append(plain)
    return out


def simplify_written_chords(text, originals):
    """The model's written answer with its chord list made plain. The pipeline then checks these chords and explains them,
    so the explanation and the chords agree. originals keeps what the model wrote."""
    prog = ap.read_progression(text)
    if prog is None or plain_chords(prog) == prog:
        return text
    originals.append((plain_chords(prog), prog))
    return " " + json.dumps(plain_chords(prog)) + "]".join(text.split("]")[1:])


def related_key(key):
    """The relative key from the theory code: E minor for G major, G major for E minor."""
    chords = tf.key_chord_names(key, tf.KEY_CHORDS)
    numerals = dict(zip(m21g.roman_numerals(chords, key), chords))
    return chord_key(numerals["vi" if key.endswith("major") else "III"])


def mood_sentence(mood, key):
    """FretBot's sentence about the mood the learner asked for. A key's mode is only a rough guide, so it says "usually"."""
    is_minor = key.endswith("minor")
    wants_sad = MOOD_WORDS[mood] == "sad"
    kind = (f"{key} is a minor key, which usually sounds softer and sadder" if is_minor
            else f"{key} is a major key, which usually sounds bright and happy")
    if is_minor == wants_sad:
        return f"You asked for something {mood}. {kind}, so it fits."
    better = "sadder" if wants_sad else "brighter"
    return f"You asked for something {mood}, but {kind}. For a {better} sound, try {related_key(key)}."


def drop_mood_sentences(text, question_input, key, prog):
    """Removes the model's sentence about the overall mood, the way drop_wrong_tips removes a wrong tip. The rest must
    pass every check and still explain something; otherwise the answer stays unchanged."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    dropped = [s for s in sentences if _MOOD_CLAIM_RE.search(s) and _WHOLE_RE.search(s)]
    keep = [s for s in sentences if s not in dropped]
    remaining = " ".join(keep)
    if not dropped or len(keep) < MIN_SENTENCES_LEFT or all_problems(remaining, question_input, key, prog):
        return text, []
    return remaining, dropped


def use_asked_mood(req, key, prog, text, report):
    """(explanation, note) for a request that names a mood: the model's own mood sentence out, FretBot's sentence in."""
    if not req.mood:
        return text, ""
    question_input = tf.add_facts(f"key: {key}; progression: {' - '.join(prog)}")
    text, dropped = drop_mood_sentences(text, question_input, key, prog)
    sentence = mood_sentence(req.mood, key)
    report["mood"] = {"asked": req.mood, "sentence": sentence, "dropped": dropped}
    return text, f"\n\n{sentence}"


def do_generation(req, model, memory_records, user_text, **rest):
    if req.must_include:
        return generate_around(req, model, user_text, memory_records=memory_records, **rest)
    key, note = req.key, ""
    if not key:
        for r in memory_records:  # the key the learner has been practising in (session memory)
            k, _ = find_key(r["content"]) if r["memory_type"] == "current_goal" else (None, None)
            if k:
                key, req.key_source = k, "memory"
                break
    if not key:  # a sad request should not start in a bright key
        key = "A minor" if req.mood and MOOD_WORDS[req.mood] == "sad" else "C major"
        req.key_source = "default"
    item = {"key": key, "question": ap.app_question(key, GENERATION_INSTRUCTION.format(key=key))}
    keep_sevenths, originals = bool(_ASKS_SEVENTHS_RE.search(user_text)), []
    if req.key_follow_up:  # the model cannot follow "how about A major" alone, so it gets the whole request
        user_text = GENERATION_INSTRUCTION.format(key=key)

    def write_progressions(questions, prefixes, attempt):
        texts = [model.progression(q, p) for q, p in zip(questions, prefixes)]
        return texts if keep_sevenths else [simplify_written_chords(t, originals) for t in texts]

    def write_explanations(questions, attempt):
        # the teacher answers the learner's own message; the checker still reads the question's facts. A wrong shape
        # claim comes back empty, so answer_questions (the paper's code, unchanged) rejects it and tries again.
        texts = []
        for q in questions:
            text = model.explanation(dict(q, instruction=user_text), system=TEACHER_PROMPT)
            chords = tf.extract_progression_chords(q["input"])
            text, dropped = drop_wrong_tips(text, q["input"], key, chords)
            dropped_sentences.extend(dropped)
            problems = live_problems(text, chords)
            shape_rejected.extend(p["type"] for p in problems)
            if problems:
                log_rejected_try(sorted({p["type"] for p in problems}), text)
            texts.append("" if problems else text)
        return texts

    shape_rejected, dropped_sentences = [], []
    res = ap.answer_questions([item], write_progressions, write_explanations)[0]
    answer = json.loads(res["answer"])
    report = dict(answer["validation_report"], final_errors=res["final_errors"], schema_errors=res["schema_errors"])
    if dropped_sentences:
        report["dropped_sentences"] = dropped_sentences
    if shape_rejected:
        report["live_checks_rejected"] = shape_rejected
        report["explanation"] = dict(report["explanation"], live_checks=shape_rejected)
    if req.genre:
        report["genre_note"] = ("version 1 keeps the evaluated app question, which has no genre: the genre is "
                                "recorded but not given to the model")
    prog, nums = answer["progression"], answer["roman_numerals"]
    for shown, written in originals:
        if shown == prog:
            report["plain_chords"] = {"model_wrote": written, "shown": shown}
    explanation, mood_note = use_asked_mood(req, key, prog, answer["explanation"], report)
    note = mood_note + note
    text = f"Here is a beginner progression in {key}: {numerals_text(prog, nums)}.\n\n{explanation}{note}"
    return {"status": answer["status"], "key": key, "progression": prog, "roman_numerals": nums,
            "explanation": explanation, "text": text, "note": note, "retry_count": answer["retry_count"],
            "report": report}


def explain(model, key, prog, instruction):
    """The pipeline's explanation step, written by the model as FretBot's teacher (TEACHER_PROMPT), for the chords
    `prog`. Returns (explanation, report, retries, status)."""
    question = {"instruction": instruction, "input": tf.add_facts(f"key: {key}; progression: {' - '.join(prog)}"),
                "output": ""}
    rejected, text, removed = [], None, []
    for _ in range(ap.MAX_TRIES):
        candidate, dropped = drop_wrong_tips(model.explanation(question, system=TEACHER_PROMPT), question["input"], key,
                                             prog)
        removed += dropped
        errors = all_problems(candidate, question["input"], key, prog)
        bad = not candidate.strip() or candidate.lstrip().startswith("{")
        if errors or bad:
            rejected.append(sorted({e["type"] if "type" in e else e["check"] for e in errors}) or ["no plain-text answer"])
            log_rejected_try(rejected[-1], candidate)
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
    if removed:
        report["dropped_sentences"] = removed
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


def chord_facts_text(chord, subject_key=None):
    """"What is a G chord?": its kind, notes and shape, from Music21 and the guitar dictionary; correct by construction."""
    s = gc.shape(chord)
    root, q, bass = tf.CHORD_PARTS_RE.match(chord).groups()
    notes = list(dict.fromkeys(p.name.replace("-", "b") for p in m21g.m21_chord(chord).pitches))
    sound = {"": "Major chords sound bright and happy.", "m": "Minor chords sound softer and a little sad.",
             "7": "Seventh chords sound a bit bluesy and want to move on.",
             "m7": "Minor seventh chords sound soft and smooth.",
             "maj7": "Major seventh chords sound dreamy and gentle."}[q or ""]
    kind = "an open chord" if s["type"] == "open" else "a barre chord"
    parts = [f"{chord} is the {chord_name(chord)} chord. It's made of the notes {ap._join(notes)} played together. {sound}",
             f"On guitar it's {kind}. From the thickest string to the thinnest, play: {spell_frets(s['frets'])}\n"
             "(x = don't play that string, 0 = play it open, a number = the fret to press)"]
    if subject_key:
        family = [c for c in dict.fromkeys(tf.key_chord_names(subject_key, tf.KEY_CHORDS)) if gc.shape(c)][:6]
        parts.append(f"{subject_key} is also the name of a key: a family of chords built around {chord} as home, such "
                     f"as {ap._join(family)}.")
    return "\n\n".join(parts)


def key_sentence(concept, key):
    """The term in a named key, with chords from the theory code, numerals checked by Music21 and the scale from Music21.
    None for a term that is the same in every key."""
    chords = tf.key_chord_names(key, tf.KEY_CHORDS)
    numerals = dict(zip(m21g.roman_numerals(chords, key), chords))
    home, major = chords[0], key.endswith("major")
    if concept == "home":
        return f"In {key}, the home chord is {home}."
    if concept == "subdominant":
        return f"In {key}, the subdominant is {numerals['IV' if major else 'iv']}."
    if concept == "dominant":
        if major:
            return f"In {key}, the dominant is {numerals['V']}, and it pulls back to {home}."
        return (f"In {key}, the dominant is {numerals['v']}. Many songs play it as {numerals['V']} instead, which pulls "
                f"back to {home} more strongly.")
    if concept == "cadence":
        five = numerals["V"]
        return f"In {key}, a common cadence goes from {five} (V) to {home} ({'I' if major else 'i'})."
    if concept == "relative":
        if major:
            return f"In {key}, the relative minor is {numerals['vi']}, a softer and sadder partner of {home}."
        return f"{key} is already a minor key. Its relative major is {numerals['III']}, a brighter partner of {home}."
    if concept == "numerals":
        return f"In {key}, " + ap._join([f"{n} is {c}" for n, c in numerals.items()]) + "."
    if concept == "key":
        return f"{key} is a family of chords built around {home}: {ap._join(chords)}."
    if concept == "scale":
        notes = list(dict.fromkeys(p.name.replace("-", "b") for p in m21g.m21_key(key).pitches))
        return f"The {key} scale is {ap._join(notes)}."
    return None


# a named key already says what these do, so the follow-up does not repeat it
ROLE_IN_KEY_SENTENCE = {"dominant", "relative"}


def concept_in_key(ids, key):
    """"How about A major?" after a concept answer. A term that does not change with the key says so."""
    parts = []
    for i in ids:
        sentence = key_sentence(i, key)
        if sentence is None:
            parts.append(f"That one works the same in every key. {GLOSSARY[i]['does']}")
        else:
            parts.append(sentence if i in ROLE_IN_KEY_SENTENCE else f"{sentence} {GLOSSARY[i]['does']}")
    return " ".join(parts)


def do_concept(req, user_text="", **_):
    """"What does home mean?": the term's fixed glossary answer, no model. A follow-up that asks what it does gets the
    role alone, and one that names a key gets the term in that key. "What is a G chord?" comes from the dictionary and
    Music21."""
    if req.subject and not req.concepts:
        text = chord_facts_text(req.subject, req.subject_key)
        return {"status": "ok", "key": req.subject_key or chord_key(req.subject), "explanation": text, "text": text,
                "progression": [req.subject], "roman_numerals": [], "related": related_chords(req.subject),
                "retry_count": 0, "report": {"source": "chord dictionary and Music21"}}
    ids = [i for i in req.concepts if i in GLOSSARY][:2]
    role_only = bool(req.follow_up and _ASKS_ROLE_RE.search(user_text))
    if req.key_follow_up:
        text = concept_in_key(ids, req.key)
    else:
        parts = [GLOSSARY[i]["does"] if role_only else f"{GLOSSARY[i]['definition']} {GLOSSARY[i]['does']}" for i in ids]
        named = [s for s in (key_sentence(i, req.key) for i in ids) if s] if req.key else []
        text = " ".join(parts + named)
    return {"status": "ok", "key": req.key, "explanation": text, "text": text, "progression": [], "roman_numerals": [],
            "related": [], "retry_count": 0, "concept": ids, "role_only": role_only,
            "new_key": bool(req.key_follow_up and any(key_sentence(i, req.key) for i in ids)),
            "report": {"source": "glossary", "concept": ids, "follow_up": req.follow_up, "key_follow_up": req.key_follow_up}}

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


def do_note(req, saved=(), **_):
    """The learner said something about themselves (already saved to memory): a short reply that says what was noted."""
    said = {"learner_profile": "Got it, I'll keep things simple for you.",
            "correction": "Thanks for telling me, I've noted what you find hard.",
            "current_goal": "Noted, I'll keep your goal in mind."}
    parts = []
    for record in saved:
        kind, content = record["memory_type"], record["content"]
        if kind == "known_chords":
            parts.append(f"Nice, you already know {content.removeprefix('The learner knows ').rstrip('.')}.")
        elif kind == "preferred_genre":
            parts.append(f"{content.removeprefix('The learner prefers ').removesuffix(' music.').capitalize()}, great "
                         "choice. I'll remember that.")
        else:
            parts.append(said[kind])
    return fixed_reply(" ".join(dict.fromkeys(parts)) or "Thanks for telling me, that helps!", {"source": "fixed text"})


def guess_questions(text, req):
    """Up to MAX_GUESSES questions FretBot can answer, from the words it recognised in a message it could not read:
    a music term, a key or a word of the message. Each one is a real question, so a tap always gets an answer."""
    guesses = [f"What is {'the' if i in ('home', 'dominant', 'subdominant', 'relative') else 'a'} {GLOSSARY[i]['label']}?"
               for i in req.concepts if i in GLOSSARY and i not in ("numerals", "major_minor", "color", "tension", "outside")]
    if "barre" in req.concepts:
        guesses.append("Show me examples of barre chords")
    if req.key:
        guesses += [f"What is {req.key}?", f"Give me a beginner chord progression in {req.key}"]
    for word in misspelled_music_words(text) + re.findall(r"[a-z]+", text.lower()):
        guesses += GUESSES_BY_WORD.get(word, [])
    return list(dict.fromkeys(guesses + list(DEFAULT_GUESSES)))[:MAX_GUESSES]


def do_help(req, user_text="", **_):
    """A greeting or a guitar message with no task: a fixed welcome, no model. A chord outside the beginner dictionary
    ("Cadd9") gets the simple chord on the same root instead."""
    if req.topic == "start":
        return fixed_reply(START_TEXT, {"source": "fixed text", "topic": "start"})
    if req.topic == "confused":
        return fixed_reply(CONFUSED_TEXT, {"source": "fixed text", "topic": "confused"})
    if req.topic == "unknown_term":
        known = suggestions_for(req.term)
        text = (f"I don't know \"{req.term}\" yet, and I don't want to guess. Here are some words I can explain: "
                f"{ap._join(known)}. Try asking \"What is a {known[0]}?\"")
        return fixed_reply(text, {"source": "fixed text", "topic": "unknown_term"})
    if not req.unsupported:
        if is_pure_greeting(user_text):
            return fixed_reply(WELCOME_TEXT, {"source": "fixed text"})
        guesses = guess_questions(user_text, req)
        return dict(fixed_reply(NOT_SURE_TEXT, {"source": "fixed text", "topic": "not_sure"}), suggestions=guesses)
    chord = req.unsupported[0]
    simple = re.match(r"[A-G][#b]?(?:m(?!aj))?", chord).group(0)
    text = (f"{chord} isn't one of my beginner chords yet, so let's start with {simple}, which is easier. "
            f"Ask me \"Show me {simple}\" and I'll light it up on the fretboard.")
    return fixed_reply(text, {"source": "fixed text", "unsupported": list(dict.fromkeys(req.unsupported))})


def do_out_of_scope(req, **_):
    """A message that is not about guitar, chords or music theory: it says so first, then shows what to ask; no model."""
    return fixed_reply(OUT_OF_SCOPE_TEXT, {"source": "fixed text", "scope": "out_of_scope"})


def famous_pattern(nums):
    """What can honestly be said about a progression's numerals, or None. Only these well-known patterns get a claim."""
    return FAMOUS_PATTERNS.get(tuple(re.sub(r"(maj7|7)$", "", n) for n in nums))


def opening(intent, out, req):
    """FretBot's first line, written by the program: it reacts to what was asked, using only computed facts."""
    prog = out.get("progression") or []
    arrow = " – ".join(prog)
    if intent == "concept":
        if out.get("new_key"):
            return f"Sure, here it is in {out['key']}."
        if req.key_follow_up:
            return "Sure, here you go."
        if out.get("role_only"):
            return "Sure, here's what it does."
        return "Sure, let's go over it again." if req.follow_up else "Good question! Let's keep it simple."
    if intent == "next_chord":
        return f"Good thinking! After {' – '.join(prog[:-1])}, try {prog[-1]}."
    if intent == "progression_generation":
        required = (out.get("report") or {}).get("progression", {}).get("must_include")
        if required:
            return f"Great idea! Here's a progression in {out['key']} that uses {ap._join(required)}."
        return f"Here's a good one to start with in {out['key']}!"
    if req.focus and req.focus in prog:
        return f"Good question! Let's see what {req.focus} does in {arrow}."
    if req.uses_last:
        return "Sure, let's go through it together."
    famous = famous_pattern(out.get("roman_numerals") or [])
    return f"Nice choice! {arrow} is {famous}." if famous else f"Nice choice! Let's look at {arrow} in {out['key']}."


def closing(intent, out):
    """FretBot's last line: one concrete next step. It warns about a barre chord only when the dictionary says one is."""
    if intent == "concept":
        ids = out.get("concept")
        if ids:
            return f"Want to keep going? Try asking \"{GLOSSARY[ids[0]]['next']}\"."
        related = out.get("related") or []
        return f"It's on the fretboard now. When you're ready, try it with {ap._join(related)}." if related \
            else "It's on the fretboard now. Take your time with it."
    if intent == "learner_note":
        return "Want to put it to use? Ask me for a beginner progression, like \"Give me a progression in G major\"."
    chords = [c for c in dict.fromkeys(out.get("progression") or []) if gc.shape(c)]
    if not chords:
        return ""
    opens = [c for c in chords if gc.shape(c)["type"] == "open"]
    barres = [c for c in chords if gc.shape(c)["type"] == "barre"]
    start = (opens or barres)[:2]
    step = f"Want to try it? Start with {ap._join(start)}"
    later = [c for c in opens + barres if c not in start]
    step += f", then add {ap._join(later)} when you're comfortable." if later else ", and switch slowly between them." \
        if len(start) > 1 else ", and take your time with it."
    full_barres = [c for c in barres if c not in gc.EASIER]
    if full_barres:
        verb = "is a barre chord" if len(full_barres) == 1 else "are barre chords"
        step += f" {ap._join(full_barres)} {verb}, so go easy on your hand."
    for chord in barres:
        if chord in gc.EASIER:  # the dictionary has a beginner shape of this one, so the learner should hear about it
            step += f" {chord} has an easy version ({spell_frets(gc.shape(chord)['frets'])}), so start there."
    return step


def compose_text(intent, out, req):
    """The chat text: FretBot's opening, the chords (for a progression answer), the model's checked answer unchanged,
    and FretBot's closing. Lookups and fixed replies are already whole."""
    prog, nums, note = out.get("progression") or [], out.get("roman_numerals") or [], out.get("note", "")
    if intent == "chord_lookup":
        return out.get("text", out["explanation"]) + note  # a chord list may have the model's note before it
    if intent in ("help", "out_of_scope"):
        return out["explanation"] + note
    if intent == "learner_note":
        return f"{out['explanation']}\n\n{closing(intent, out)}"
    first, last = opening(intent, out, req), closing(intent, out)
    last = f"\n\n{last}" if last else ""
    if intent in ("progression_generation", "progression_explanation", "next_chord") and prog:
        head = f"Chords: {numerals_text(prog, nums)}"
        progression = (out.get("report") or {}).get("progression", {})
        if progression.get("source") == "fallback" and progression.get("must_include"):
            head += ("\n(The model's own chord ideas did not pass the checks with your chords, so I built this "
                     "progression around them.)")
        elif progression.get("source") == "fallback":
            head += ("\n(The model's own chord ideas did not pass the music-theory checks, so these are a common "
                     "progression in this key.)")
        return f"{first}\n\n{head}\n\n{out['explanation']}{note}{last}"
    return f"{first}\n\n{out['explanation']}{note}{last}"


HANDLERS = {"chord_lookup": do_lookup, "progression_generation": do_generation,
            "progression_explanation": do_explanation, "next_chord": do_next_chord, "concept": do_concept,
            "learner_note": do_note, "help": do_help, "out_of_scope": do_out_of_scope}


def answer(body, engine, memory, on_event=None):
    """body: schemas.GenerateRequest (already validated). Returns the GenerateResponse fields.
    on_event: gets draft events while the model writes (POST /api/generate/stream); the answer itself is the same."""
    t0 = time.perf_counter()
    sid = body.session_id or new_session_id()
    turn = memory.add_turn(sid, "user", body.user_prompt)
    last = memory.state(sid)["last"]

    t = time.perf_counter()
    saved = memory.note_statements(sid, without_long_quotes(body.user_prompt), turn)  # a pasted answer is not about them
    write_ms = (time.perf_counter() - t) * 1000
    t = time.perf_counter()
    records = memory.retrieve(sid, body.user_prompt)
    read_ms = (time.perf_counter() - t) * 1000
    context = memory.context_block(records) if settings.MEMORY_IN_PROMPT else ""

    req = read_request(body.user_prompt, last, body.task_type, body.key, body.genre)
    if req.intent == "chord_lookup" and not req.chords and not req.chord_group:
        req.intent = "help"
    if req.intent in ("progression_explanation", "next_chord") and not req.chords and req.explanation_type != "numeral":
        req.intent = "help"
    if req.intent == "progression_explanation" and len(req.chords) < 2 and req.explanation_type != "numeral":
        req.intent = "chord_lookup" if req.chords else "help"
    model = Guarded(engine, context, on_event)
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

    text = compose_text(intent, out, req)
    t = time.perf_counter()
    progression_answer = intent in ("progression_generation", "progression_explanation", "next_chord")
    remembered = {"key": out.get("key"), "progression": prog} if progression_answer and prog else None
    if out.get("concept"):
        remembered = {"concept": out["concept"]}
    elif intent == "concept" and display:
        remembered = {"subject": display}
    if intent == "chord_lookup" and not req.chord_group:
        remembered = {"lookup": display}
    memory.add_turn(sid, "assistant", text, answer=remembered)
    memory.compress_if_needed(sid)
    write_ms += (time.perf_counter() - t) * 1000
    # why the guardrail rejected the model's tries: the reasons only, never the learner's message
    rejected = {part: report[part]["rejected"] for part in ("progression", "explanation", "next_chord")
                if isinstance(report.get(part), dict) and report[part].get("rejected")}
    if report.get("live_checks_rejected"):  # on the evaluated pipeline these tries come back empty, so name them here
        rejected["live_checks"] = report["live_checks_rejected"]
    log.info("generate intent=%s status=%s model_calls=%d ms=%.0f rejected=%s", intent, out["status"], model.calls,
             (time.perf_counter() - t0) * 1000, rejected)
    return {"status": out["status"], "intent": intent, "key": out.get("key", req.key),
            "genre": out.get("genre", req.genre), "progression": prog, "roman_numerals": out["roman_numerals"],
            "explanation": out["explanation"], "chord_shapes": shapes_of(prog + (related or [])),
            "chord_level": out.get("chord_level", cl.progression_level(prog)),  # "all chords" has every level, so none
            "validation_report": report, "retry_count": out.get("retry_count", 0),
            "safe_default_triggered": out["status"] == "safe_default", "memory_used": memory_used,
            "session_id": sid, "model": engine.name if model.calls and not out.get("no_model") else "none", "text": text,
            "displayChord": display, "relatedChords": related or [], "suggestions": out.get("suggestions", []),
            "timings_ms": {"total": round((time.perf_counter() - t0) * 1000, 1), "model": round(model_ms, 1),
                           "memory_read": round(read_ms, 2), "memory_write": round(write_ms, 2)}}
