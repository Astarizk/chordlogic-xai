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

import contextvars
import json
import logging
import random
import re
import time

import settings  # noqa: F401  (puts model_code/ on the import path first)

import app_pipeline as ap
import chord_levels as cl
import chord_library
import guitar_chords as gc
import music21_guard as m21g
import theory_facts as tf
from engine import TEACHER_PROMPT, teacher_prompt  # noqa: F401
from glossary import GLOSSARY, suggestions_for
from intent import (MOOD_WORDS, find_key, has_non_latin, infer_key, is_pure_greeting, misspelled_music_words,
                    numerals_to_chords, read_request, without_long_quotes)
from intent import MAJOR_TONICS, MINOR_TONICS, numeral_chord
from memory import new_session_id

log = logging.getLogger("chordlogic")

GENERATION_INSTRUCTION = "Give me a beginner chord progression in {key} and explain it."  # a training wording
# The keys used when the learner names none. They all have easy open chords. A new key is picked each time, and never
# the key of the last answer, so the learner does not get C major every time.
DEFAULT_KEYS = ("G major", "C major", "D major", "A major", "E major")
SAD_DEFAULT_KEYS = ("A minor", "E minor", "D minor")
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
# Version 2: a message in another language, or one that asks for another language. No model.
ENGLISH_ONLY_TEXT = ("Sorry, I can only answer in English. I'm FretBot, and I teach guitar chords and beginner music "
                     "theory in English. You can ask me, for example:\n\n"
                     "- Give me a chord progression in A minor\n"
                     "- Show me an Am chord")
# Version 2 fixed replies for scope edges found in the stress test (no model: FretBot has no facts for these)
OTHER_INSTRUMENT_TEXT = ("I only teach acoustic guitar chords, so I can't show {term} shapes. If you have a guitar nearby, "
                         "ask me \"Show me a C chord\" and I'll light it up on the fretboard.")
HISTORY_TEXT = ("I teach guitar chords and beginner music theory, not music history, so I'd rather not guess. You can "
                "ask me, for example:\n\n- Show me a G chord\n- Give me a beginner chord progression in G major")
LYRICS_TEXT = ("I can't write lyrics. I help with the chords under a song. Would you like a progression to write your "
               "words over? For example: \"Give me a sad progression\".")
SONG_TEXT = ("I can't teach the chords of a song, because I have no facts about songs and I don't want to give you "
             "wrong chords. I can give you a beginner progression to practice instead, for example: \"Give me a pop "
             "progression in G\".")
CIRCLE_TEXT = ("The circle of fifths puts the 12 major keys in a circle, each one five notes above the last: C, G, D, "
               "A, E, B, F#, Db, Ab, Eb, Bb, F and back to C. Keys next to each other share all but one note, so "
               "their chords mix well. For a guitar beginner, the most useful part is that the keys with easy open "
               "chords, C, G, D, A and E, sit right next to each other.")


# Version 2: "Am I playing it right?" FretBot cannot hear the guitar, so it says how to check. No model.
CHECK_PLAYING_TEXT = ("I can't hear your guitar, but you can check it yourself. Play each string of the chord one at a "
                      "time: every note should ring clearly. If a note buzzes, press a little harder, just behind the "
                      "fret. If a note sounds dead, curl your finger so it doesn't touch the string next to it. Ask me "
                      "\"Show me G\" (or any chord) to compare your fingers with the diagram.")
# Version 2: a chord name with symbols or numbers stuck to it ($"#1*#Am, Am123), or the word "chord" with no question.
UNREADABLE_TEXT = ("I couldn't read that chord name. I can only use the 60 chords in my list, written like G, Am, C#m, "
                   "F#m7, Bb or D/F#. You can ask me, for example:\n\n"
                   "- Give me a chord progression in G major\n"
                   "- Show me an Am chord\n"
                   "- Show me all the chords")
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
_TIP_PROBLEMS = {"barre_tip", "capo_tip", "guitar_shape", "off_topic"}
# Version 2: a sentence about songs, artists, bands or other topics is dropped from the model's answer. FretBot has no
# facts about songs, so any claim about one cannot be checked.
_OFF_TOPIC_RE = re.compile(r"\b(?:songs? (?:like|such as|by|called)|famous songs?|hit songs?|artists?|bands?|singers?|"
                           r"albums?|the beatles|taylor swift|ed sheeran|oasis|wonderwall|let it be|weather|movies?|"
                           r"video games?|football|basketball|politic\w*)\b", re.I)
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
    picks = [c for c in dict.fromkeys(picks) if c != chord and gc.shape(c)]
    if settings.V2:
        picks = [c for c in picks if chord_library.in_study(c)]
    return picks[:4]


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


# Version 2: "the open shapes Bb, F and Gm", "Bm (open)", "D (barre)": a shape claim about named chords
_OPEN_LIST_RE = re.compile(rf"\bopen (?:chord )?shapes?,?\s+(?:of\s+|like\s+|such as\s+|for\s+)?"
                           rf"((?:{tf.CHORD})(?:(?:,\s*|,?\s+and\s+)(?:{tf.CHORD}))*)(?![A-Za-z0-9#/])")
_SHAPE_TAG_RE = re.compile(rf"(?<![A-Za-z0-9#/])({tf.CHORD}) \((open|barre)(?: chords?| shapes?)?\)")


def named_shape_problems(text):
    """Version 2: the open or barre claims about chords named in a list or in brackets that the dictionary says are
    wrong. The easy F counts as a small barre, so it is left alone."""
    problems = []
    for m in _OPEN_LIST_RE.finditer(text):
        for chord in tf.CHORD_RE.findall(m.group(1)):
            if gc.shape(chord) and gc.shape(chord)["type"] != "open" and chord not in gc.EASIER:
                problems.append({"type": "guitar_shape", "chord": chord, "said": "open", "truth": "barre",
                                 "clause": m.group(0)})
    for m in _SHAPE_TAG_RE.finditer(text):
        chord, said = m.group(1), m.group(2)
        if gc.shape(chord) and gc.shape(chord)["type"] != said and chord not in gc.EASIER:
            problems.append({"type": "guitar_shape", "chord": chord, "said": said, "truth": gc.shape(chord)["type"],
                             "clause": m.group(0)})
    return problems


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
    if settings.V2:
        problems += named_shape_problems(text)
        for name in outside_study(text):
            problems.append(problem("outside_60_chords", name))
        if _OFF_TOPIC_RE.search(text):
            problems.append(problem("off_topic", _OFF_TOPIC_RE.search(text).group(0)))
        if has_non_latin(text):  # FretBot answers only in English
            problems.append(problem("not_english", "letters of another script"))
        problems += string_claim_problems(text)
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


# The strings in words, from the thickest (6th, low E) to the thinnest (1st, high E), as in the dictionary frets
_STRING_WORDS = [(r"6th|sixth|low E|thickest", 0), (r"5th|fifth|A", 1), (r"4th|fourth|D", 2), (r"3rd|third|G", 3),
                 (r"2nd|second|B", 4), (r"1st|first|high E|thinnest", 5)]
_STRING_CLAIM_RE = re.compile(r"\b(?:the )?(" + "|".join(w for w, _ in _STRING_WORDS) + r") strings?\b", re.I)
_FRET_VERB_RE = re.compile(r"\b(?:place|put|press|fret|hold|start|use|uses|using|finger|play)\w*\b", re.I)


def string_claim_problems(text):
    """Version 2: "place your fingers on the sixth string for C and D": a chord said to use a string its dictionary
    shape does not play (x) is a wrong fact. Each sentence is checked on its own."""
    out = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        claims = _STRING_CLAIM_RE.findall(sentence)
        if not claims or not _FRET_VERB_RE.search(sentence):
            continue
        rest = re.sub(r"\b(?:low |high )?[A-G] strings?\b", " ", sentence)
        chords = [c for c in dict.fromkeys(tf.CHORD_IN_PROSE_RE.findall(rest)) if gc.shape(c)]
        for word in claims:
            index = next(i for w, i in _STRING_WORDS if re.fullmatch(w, word, re.I))
            for chord in chords:
                if gc.shape(chord)["frets"][index] < 0:
                    out.append({"type": "string_claim", "chord": chord, "said": f"{word} string", "truth": "",
                                "clause": sentence})
    return out


def outside_study(text):
    """The chord names in a text that are not among the study's 60 chords ("Gmaj9", "Ebm7"). The note names of
    strings ("the low E string") are not chords."""
    names = tf.CHORD_IN_PROSE_RE.findall(re.sub(r"\b(?:low |high |thick |thin )?[A-G] strings?\b", " ", text))
    return [n for n in dict.fromkeys(names) if not chord_library.in_study(n)]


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
    # Version 2: a side sentence about a chord that is not in the progression ("Next, find D, the V chord") is dropped
    # too, so the rest of a good answer is not thrown away for it.
    can_drop = _TIP_PROBLEMS | ({"invented_chord", "string_claim"} if settings.V2 else set())
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        kinds = {p.get("type", p.get("check")) for p in all_problems(sentence, question_input, key, prog)}
        if kinds and kinds <= can_drop:
            dropped.append(sentence)
        else:
            keep.append(sentence)
    remaining = " ".join(keep)
    if settings.V2 and len(dropped) > len(keep):  # more than half removed: the answer is rejected, not shown cut
        return text, []
    if not dropped or len(keep) < MIN_SENTENCES_LEFT or all_problems(remaining, question_input, key, prog):
        return text, []
    for sentence in dropped:
        log.info("dropped sentence: %s", sentence)
    return remaining, dropped


def spell_frets(frets):
    return " ".join("x" if f < 0 else str(f) for f in frets)


FINGER_NAMES = {1: "1st finger (index)", 2: "2nd finger (middle)", 3: "3rd finger (ring)", 4: "4th finger (pinky)"}
STRING_NAMES = ("6th", "5th", "4th", "3rd", "2nd", "1st")  # the frets go from the thickest string (6th, low E) down


def _strings(indexes):
    names = [STRING_NAMES[i] for i in indexes]
    return (names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]) + \
        (" string" if len(names) == 1 else " strings")


def how_to_play(chord):
    """"How to play <chord>": numbered steps built from the dictionary shape (no model). The finger numbers come
    from the chord library's fingering of the 60 chords; a chord without one gets only the string and fret steps."""
    frets = gc.shape(chord)["frets"]
    entry = chord_library.chord_entry(chord) if chord_library.in_study(chord) and chord in chord_library.VOCABULARY \
        else None
    fingers = entry["fingerNumbers"] if entry else None
    steps, done = [], set()
    if entry:
        for barre in entry["barres"]:
            covered = range(barre["fromString"], barre["toString"] + 1)
            what = "all six strings" if len(covered) == 6 else f"the {STRING_NAMES[covered[0]]} to " \
                f"{STRING_NAMES[covered[-1]]} strings"
            steps.append(f"Lay your {FINGER_NAMES[barre['finger']]} flat across {what} at fret {barre['fret']} "
                         "(a barre).")
            done.update(i for i in covered if frets[i] == barre["fret"] and fingers[i] == barre["finger"])
        pressed = sorted((i for i in range(6) if frets[i] > 0 and i not in done), key=lambda i: (fingers[i], -i))
        for i in pressed:
            steps.append(f"Put your {FINGER_NAMES[fingers[i]]} on the {STRING_NAMES[i]} string, fret {frets[i]}.")
    else:
        for i in range(6):
            if frets[i] > 0:
                steps.append(f"Press the {STRING_NAMES[i]} string at fret {frets[i]}.")
    open_strings = [i for i in range(6) if frets[i] == 0]
    if open_strings:
        steps.append(f"Let the {_strings(open_strings)} ring open (0).")
    muted = [i for i in range(6) if frets[i] < 0]
    if muted:
        steps.append(f"Don't play the {_strings(muted)} (x).")
    first = next(i for i in range(6) if frets[i] >= 0)
    steps.append(f"Strum from the {STRING_NAMES[first]} string down to the 1st string.")
    return f"How to play {chord}:\n" + "\n".join(f"{n}. {step}" for n, step in enumerate(steps, 1))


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
    if settings.V2:
        parts.append(how_to_play(chord))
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
    if flt.get("levels") and cl.chord_level(chord) not in flt["levels"]:
        return False
    return ((flt.get("level") is None or cl.chord_level(chord) == flt["level"])
            and (flt.get("type") is None or kind == flt["type"])
            and (flt.get("shape") is None or gc.shape(chord)["type"] == flt["shape"]))


def filter_name(flt):
    """The filters in words: "Level 3 · Early-intermediate barre minor chords"."""
    words = [f"Level {flt['level']} · {cl.LABELS[flt['level']]}"] if flt.get("level") else []
    if flt.get("levels"):  # "the easiest and hardest chords": Level 1 and Level 3
        words = [" and ".join(f"Level {lv} · {cl.LABELS[lv]}" for lv in flt["levels"])]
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
    if not any(flt.get(k) is not None for k in ("level", "levels", "type", "shape")):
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
    filtered = any(flt.get(k) is not None for k in ("level", "levels", "type", "shape"))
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
                       ("capo_tip", re.compile(r"\bcapos?\b", re.I)),
                       # "move C up a fret", "with all fingers on the fretboard": shape moves the facts never give
                       ("fret_move", re.compile(r"\b(?:up|down) (?:a|one|two|three) frets?\b|\ball (?:of )?(?:your |the )?"
                                                r"(?:four )?fingers on\b", re.I)))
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


_IT_LEVEL_CLAIM_RE = re.compile(rf"(?<![A-Za-z0-9#/])({tf.CHORD})\b[^.!?]{{0,40}}?\b(?:it|this chord) (?:is|'s) "
                                r"(?:also )?(?:a |an |in )?(?:\w+ )?level (\d)", re.I)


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
    if settings.V2:  # "Cmaj7 because it is a level 1 chord": the level claim comes after "it"
        for m in _IT_LEVEL_CLAIM_RE.finditer(text):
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
    what = filter_name(flt) if any(flt.get(k) is not None for k in ("level", "levels", "type", "shape")) \
        else "all the chords"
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
        candidate = model.explanation(question, system=teacher_prompt(), max_tokens=LIST_NOTE_MAX_TOKENS).strip()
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
    near = flt.get("near_key")
    in_key = [c for c in tf.key_chord_names(near, tf.KEY_CHORDS) if c in chords] if near else []
    if in_key:  # after a progression: the chords of its key first ("hard chords" after D major -> Bm and F#m)
        nums = m21g.roman_numerals(in_key, near)
        text = (f"For your progression in {near}, these {filter_name(flt)} fit the key: "
                + ", ".join(f"{c} ({n})" for c, n in zip(in_key, nums)) + ". Start with them.\n\n" + text)
        chords = in_key + [c for c in chords if c not in in_key]
        report["near_key"] = {"key": near, "chords": in_key}
    # The chat draws up to 8 chords as diagrams. The full list is in the text and in the chord library.
    shown = chords[:8]
    out = {"status": "ok", "key": None, "explanation": text, "text": text, "progression": shown,
           "roman_numerals": [], "related": shown[1:], "retry_count": 0,
           # the text already gives each chord's level, so no level badge (it would name every chord again)
           "chord_level": None, "report": report}
    return with_list_note(out, model, chords, flt, user_text)


# ---- version 2: the model writes a short teacher's note on top of the dictionary's answer --------------------------
NOTE_INSTRUCTION = ('The learner asked: "{asked}". {what} Write 2 to 4 short sentences as their guitar teacher: '
                    "answer what they asked, using only the facts given, and end with one practice tip. Name only "
                    "chords from the facts.{no_numbers}")
NO_NUMBERS = " Do not write fret or string numbers: FretBot shows the exact shape right after your note."
_NUMBER_RE = re.compile(r"\d")
# "every note is open", "all the strings are open": never true for a chord of the list
_ALL_OPEN_CLAIM_RE = re.compile(r"\b(?:every|all(?: the| of the)?|each)\s+(?:notes?|strings?)\b[^.!?]*\bopen\b", re.I)
# Claims that need a key: "in this key", "its Roman numeral is ...", "its job in the key"
_NO_KEY_CLAIM_RE = re.compile(r"\b(?:this|the) key\b|\bin a (?:major|minor) key\b|\broman numerals?\b|\bnumerals? "
                              r"(?:is|of)\b|\bscale\b|\bhome chord\b|\btonic\b", re.I)


def chord_facts(chords):
    """Each chord's facts from the guitar dictionary, Music21 and chord_levels.py, as the model gets them."""
    parts = []
    for c in chords:
        s = gc.shape(c)
        notes = ", ".join(dict.fromkeys(p.name.replace("-", "b") for p in m21g.m21_chord(c).pitches))
        parts.append(f"{c} ({chord_name(c)}): {s['type']} chord, notes {notes}, level {cl.chord_level(c)} "
                     f"({cl.LABELS[cl.chord_level(c)]})")
    return "; ".join(parts)


def note_problems(text, facts, chords, key, numbers_ok, allowed_topics=()):
    """Everything wrong in a lookup or concept note: the chord question checks, and the things a note has no facts
    for (a song, the mood of a chord, a capo tip, a wrong meaning of "barre" or "open chord"), as in a chord list
    note. allowed_topics: the topics the question itself is about ("capo" for "What is a capo?")."""
    problems = chord_question_problems(text, facts, chords, key)
    for kind, pattern in _NOTE_OFF_TOPIC_RES:
        if kind not in allowed_topics and pattern.search(text):
            problems.append({"type": kind, "chord": None, "said": pattern.search(text).group(0), "truth": "",
                             "clause": ""})
    if _BARRE_MEANING_RE.search(text) or (_OPEN_MEANING_RE.search(text) and not _OPEN_TRUE_RE.search(text)):
        problems.append({"type": "wrong_meaning", "chord": None, "said": "barre or open chord", "truth": "",
                         "clause": ""})
    if _ALL_OPEN_CLAIM_RE.search(text):  # no chord of the list has every string open
        problems.append({"type": "guitar_shape", "chord": None, "said": _ALL_OPEN_CLAIM_RE.search(text).group(0),
                         "truth": "", "clause": ""})
    if not key and "no_key_given" not in allowed_topics and _NO_KEY_CLAIM_RE.search(text):  # no key was given, so "in this key" or "its numeral" is invented
        problems.append({"type": "no_key_given", "chord": None, "said": _NO_KEY_CLAIM_RE.search(text).group(0),
                         "truth": "", "clause": ""})
    if not numbers_ok and _NUMBER_RE.search(text):
        problems.append({"type": "numbers", "chord": None, "said": _NUMBER_RE.search(text).group(0), "truth": "",
                         "clause": ""})
    return problems


def teacher_note(model, user_text, what, facts, chords, key=None, numbers_ok=False, allowed_topics=()):
    """The model's checked answer for a lookup or a concept. Returns (text or "", report).
    A sentence with a problem is dropped, and at least MIN_SENTENCES_LEFT good ones must stay. MAX_TRIES tries,
    then "" (the caller shows the fixed text). The note is short (LIST_NOTE_MAX_TOKENS), so it stays quick."""
    question = {"instruction": NOTE_INSTRUCTION.format(asked=" ".join(user_text.split())[:200], what=what,
                                                       no_numbers="" if numbers_ok else NO_NUMBERS),
                "input": f"chord question; chords: {', '.join(chords) or 'none'}; {facts}", "output": ""}
    rejected, removed, note = [], [], ""
    for _ in range(ap.MAX_TRIES):
        candidate = model.explanation(question, system=teacher_prompt(), max_tokens=LIST_NOTE_MAX_TOKENS).strip()
        if model.error:
            break
        if not candidate or candidate.startswith("{"):
            rejected.append(["no plain-text answer"])
            continue
        keep, dropped = [], []
        for sentence in re.split(r"(?<=[.!?])\s+", candidate):
            # a sentence copied from the facts (the glossary's meaning) is already shown, so it is not repeated
            copied = len(sentence) > 20 and (sentence.strip().lower() in facts.lower() or sentence in keep)
            bad = copied or note_problems(sentence, question["input"], chords, key, numbers_ok, allowed_topics)
            (dropped if bad else keep).append(sentence)
        text = " ".join(keep)
        mostly_dropped = settings.V2 and len(dropped) > len(keep)  # version 2: a cut-up answer is tried again
        if len(keep) >= MIN_SENTENCES_LEFT and not mostly_dropped and not note_problems(
                text, question["input"], chords, key, numbers_ok, allowed_topics):
            note, removed = text, dropped
            break
        kinds = sorted({p.get("type", p.get("check")) for p in note_problems(
            candidate, question["input"], chords, key, numbers_ok, allowed_topics)} or {"too short"})
        rejected.append(kinds)
        log_rejected_try(kinds, candidate)
    source = "model" if note else ("model_offline" if model.error else "fallback")
    report = {"source": source, "model_tries": len(rejected) + bool(note), "rejected": rejected,
              "checks": ["only the study's 60 chords", "only chords from the facts", "open or barre shape (guitar "
                         "dictionary)", "live chat checks"] + ([] if numbers_ok else ["no fret numbers"])
              + (["rule-engine checker (theory_facts)", "Roman numerals (Music21)"] if key else [])}
    if removed:
        report["dropped_sentences"] = removed
    return note, report


def with_teacher_note(out, model, user_text, what, facts, chords, key=None):
    """Version 2: the model's checked note before the dictionary's fixed answer. The shape, the frets and the
    diagram stay exactly as the dictionary made them. If the note fails the checks, the fixed answer alone is the
    Safe Default; if the model is offline, the fixed answer is shown as before."""
    if not settings.V2 or not settings.MODEL_NOTES or model is None:
        return out
    note, report = teacher_note(model, user_text, what, facts, chords, key)
    out["report"] = dict(out["report"], explanation=report)
    if report["source"] == "model_offline":
        out["no_model"] = True
    elif report["source"] == "fallback":
        out["status"], out["retry_count"] = "safe_default", max(0, len(report["rejected"]) - 1)
    else:
        out["retry_count"] = report["model_tries"] - 1
        out["explanation"] = note
        out["text"] = f"{note}\n\n{out['text']}"
    return out


def keys_of_chord(chord, limit=4):
    """[(key, numeral)] of the keys that have the chord, the key where it is home first, then the easy keys. Names are
    compared by sound, so A# is found in Bb major. A slash chord is read as its main chord (D/F# as D)."""
    main = chord.split("/")[0]
    sound = chord_library.chord_sound(main)
    found = []
    for mode, tonics in (("major", MAJOR_TONICS), ("minor", MINOR_TONICS)):
        for tonic in tonics:
            key = f"{tonic} {mode}"
            for name in tf.key_chord_names(key, tf.KEY_CHORDS) + tf.key_chord_names(key, tf.KEY_SEVENTHS):
                if chord_library.chord_sound(name) == sound:
                    found.append((key, tf.chord_numeral(name, key)))
                    break
    found = list(dict.fromkeys(found))
    easy = DEFAULT_KEYS + SAD_DEFAULT_KEYS
    found.sort(key=lambda kn: (kn[1].lstrip("b#").rstrip("maj7m7").upper() not in ("I",),
                               kn[0] not in easy, kn[0].endswith("minor")))
    return found[:limit]


def chord_key_text(chord):
    """Version 2: "What key is Bm in?" A chord is in more than one key: the keys from the theory code, no model."""
    keys = keys_of_chord(chord)
    if not keys:
        return f"{chord} is not one of the main chords of any major or minor key, so it is used as a color chord."
    parts = [f"{k} (its {n} chord)" for k, n in keys]
    head = f"A chord is not in only one key. {chord} is in {ap._join(parts)}."
    if "/" in chord:  # D/F# is D with another bass note, so it has D's keys
        main, bass = chord.split("/")
        head = (f"A chord is not in only one key. {chord} is {main} with {bass} in the bass, so it fits the keys of "
                f"{main}: {ap._join(parts)}.")
    home = [k for k, n in keys if n.rstrip("maj7m7").upper() == "I"]
    if home:
        head += f" It sounds most at home in {home[0]}, where {chord.split('/')[0]} is the home chord."
    return head


def chord_level_text(chord):
    """Version 2: "Is Bm a hard chord?" The level from chord_levels.py and the shape from the dictionary, no model."""
    info = cl.level_info(chord)
    word = {1: "an easy chord", 2: "a good next-step chord", 3: "one of the harder chords"}[info["level"]]
    return f"{chord} is {word}: Level {info['level']} ({info['label']}) in my list of 60. It is {info['why']}."


def do_lookup(req, model=None, user_text="", **_):
    if req.chord_group == "list":
        return do_chord_list(req, model, user_text)
    if req.chord_group:
        chords = CHORD_GROUPS[req.chord_group][0]
        text = chord_group_text(req.chord_group)
        out = {"status": "ok", "key": None, "explanation": text, "text": text, "progression": chords,
               "roman_numerals": [], "related": chords[1:], "retry_count": 0,
               "report": {"source": "chord dictionary", "chord_group": req.chord_group}}
        what = f"FretBot shows them these {CHORD_GROUPS[req.chord_group][1]}."
        return with_teacher_note(out, model, user_text, what, chord_facts(chords), chords)
    chord = req.chords[0]
    text = lookup_text(chord)
    if settings.V2 and req.chord_ask == "position":  # "What is the second chord?" after a progression
        place = {0: "first", -1: "last"}.get(int(req.numeral), ["first", "second", "third", "fourth", "fifth", "sixth",
                                                                "seventh", "eighth"][int(req.numeral)])
        num = tf.chord_numeral(chord, req.key) if req.key else None
        text = f"The {place} chord is {chord}" + (f", the {num} chord in {req.key}" if num else "") + f".\n\n{text}"
    elif settings.V2 and req.chord_ask == "progression":  # "show me how to play it" after a progression
        others = [c for c in req.must_include if c != chord]
        text = (f"Here is the first chord of your progression, {chord}." + (
            f" Tap {ap._join(others)} below to see the others." if others else "") + f"\n\n{text}")
    elif settings.V2 and (req.chord_ask or "").startswith("already_"):  # "the minor one" after Bm
        word = req.chord_ask.split("_", 1)[1]
        text = f"{chord} is already a {word} chord, so here it is again.\n\n{text}"
    if settings.V2 and req.chord_ask == "key":  # "What key is Bm in?": the answer first, then the shape
        text = f"{chord_key_text(chord)}\n\n{text}"
    elif settings.V2 and req.chord_ask == "level" and cl.level_info(chord):  # "Is Bm a hard chord?"
        text = f"{chord_level_text(chord)}\n\n{text}"
    related = related_chords(chord)
    if settings.V2 and req.chord_ask == "progression":
        related = [c for c in req.must_include if c != chord]
    out = {"status": "ok", "key": None, "explanation": text, "text": text, "progression": [chord],
           "roman_numerals": [], "related": related, "retry_count": 0, "report": {"source": "chord dictionary"}}
    what = f"FretBot shows them how to play {chord} on the fretboard."
    facts = chord_facts([chord]) + (f"; chords that go well with it: {', '.join(related)}" if related else "")
    return with_teacher_note(out, model, user_text, what, facts, [chord] + related)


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


def key_spelling(chord, key):
    """Version 2: the chord with the key's spelling ("Eb" in G# major -> "D#"). A chord outside the key stays as it is."""
    sound = chord_library.chord_sound(chord)
    for name in tf.key_chord_names(key, tf.KEY_CHORDS) + tf.key_chord_names(key, tf.KEY_SEVENTHS):
        if chord_library.chord_sound(name) == sound:
            return name
    return chord


def spelled_like(key, chords):
    """Version 2: the key spelled the way the learner spelled the chords. "A progression with G#" is in G# major, not
    Ab major, so the answer does not show Ab and G# as two chords."""
    tonic, mode = key.split()
    roots = [tf.CHORD_PARTS_RE.match(c).group(1) for c in chords]
    if "b" in tonic and any("#" in r for r in roots):
        tonic = tf.SHARP_SPELLING[tf.PITCH_CLASS[tonic]]
    elif "#" in tonic and any(r.endswith("b") for r in roots):
        tonic = tf.FLAT_SPELLING[tf.PITCH_CLASS[tonic]]
    return f"{tonic} {mode}"


def generate_around(req, model, user_text, **rest):
    """"Give me a progression with D and E": the model tries to write one that uses the chords, under the same checks
    as any generated progression (3-8 chords, 3 different, in the key, in the dictionary). Chords that fit no one key
    cannot make a beginner progression, so the answer explains them instead and says so."""
    required, key, note = req.must_include, req.key, ""
    if not key:
        key, req.key_source = infer_key(required), "inferred"
        if settings.V2:
            key = spelled_like(key, required)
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
        if not why and settings.V2 and not all(chord_library.in_study(c) for c in candidate):
            why = "outside_60_chords"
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


def only_study_chords(text):
    """Version 2: a written progression with a chord outside the study's 60 comes back empty, so the pipeline's
    check rejects it and the model tries again (then the Safe Default)."""
    prog = ap.read_progression(text)
    if settings.V2 and prog and not all(chord_library.in_study(c) for c in prog):
        log.info("rejected try ['outside_60_chords']: %s", prog)
        return ""
    return text


def only_open_chords(text, last_prog):
    """"Make it easier": a written progression with a barre chord, or the same chords as before, comes back empty,
    so the pipeline's check rejects it and the model tries again (then the Safe Default)."""
    prog = ap.read_progression(text)
    if prog and any(gc.shape(c) is None or gc.shape(c)["type"] != "open" for c in prog):
        # Am - F - C - G: the barre chord F is left out. If 3 different open chords are left, that list is used.
        kept = []
        for c in prog:
            if gc.shape(c) and gc.shape(c)["type"] == "open" and (not kept or kept[-1] != c):
                kept.append(c)
        if len(set(kept)) >= ap.MIN_DISTINCT and ap.PROG_MIN <= len(kept) <= ap.PROG_MAX and kept != last_prog:
            log.info("left out barre chords: %s -> %s", prog, kept)
            return " " + json.dumps(kept) + "]".join(text.split("]")[1:])
    if prog and (any(gc.shape(c) is None or gc.shape(c)["type"] != "open" for c in prog) or prog == last_prog):
        log.info("rejected try ['not_easier']: %s", prog)
        return ""
    return text


def not_the_same(text, last_prog):
    """"Give me another one": a written progression with the same chords as the last answer comes back empty, so the
    pipeline's check rejects it and the model tries again."""
    prog = ap.read_progression(text)
    if prog and prog == last_prog:
        log.info("rejected try ['same_as_last']: %s", prog)
        return ""
    return text


def all_open(prog):
    return all(gc.shape(c) and gc.shape(c)["type"] == "open" for c in prog)


# ---- open chords only (version 2): beginner, easy and sad progressions, and "Make it easier" ----------------------
OPEN_ONLY = contextvars.ContextVar("open_only", default=False)
_BEGINNER_ASK_RE = re.compile(r"\b(?:beginners?|easy|easier|easiest|simple|simpler|basic|starter)\b", re.I)
OPEN_ORDER = {"major": ("I", "IV", "V", "vi", "ii", "iii"), "minor": ("i", "III", "VII", "VI", "iv", "v")}
_paper_fallback = ap.fallback_progression


def wants_open_chords(req, user_text):
    """Version 2: a beginner, easy or sad progression, or "Make it easier", uses only open chords."""
    if not settings.V2:
        return False
    sad = bool(req.mood and MOOD_WORDS[req.mood] == "sad")
    if not req.easier and re.search(r"\bbarre", user_text, re.I):  # "a beginner progression with barre chords"
        return False
    return bool(req.easier or sad or _BEGINNER_ASK_RE.search(user_text))


# Styles the model was not trained on (it knows beginner pop, rock and country). Version 2 says so.
_OTHER_GENRE_RE = re.compile(r"\b(jazz|blues|bluesy|funk|funky|metal|reggae|r&b|rnb|soul|gospel|classical|bossa nova|"
                             r"latin|edm|hip hop|rap|punk|folk|kpop|k-pop|opm)\b", re.I)


def genre_note(user_text, key):
    """Version 2: "Give me a jazz progression": the answer says the style is not one the model knows. For blues it
    also names the I, IV and V chords of the key, the chords of a basic blues."""
    m = _OTHER_GENRE_RE.search(user_text) if settings.V2 else None
    if not m:
        return ""
    style = m.group(1).lower().replace("bluesy", "blues").replace("funky", "funk")
    note = (f"\n\nI only know beginner pop, rock and country styles, so this is a beginner progression in {key}, "
            f"not a real {style} one.")
    if style == "blues" and key.endswith("major"):
        names = {tf.chord_numeral(c, key, seventh=False): c for c in tf.key_chord_names(key, tf.KEY_CHORDS)}
        three = [names.get(n) for n in ("I", "IV", "V")]
        if all(three):
            sevens = [c + "7" for c in three]
            sevens = f" (often played as {ap._join(sevens)})" if all(chord_library.in_study(c) for c in sevens) else ""
            note += f" A basic blues uses the I, IV and V chords: {ap._join(three)}{sevens}."
    return note


def open_fallback(key):
    """The paper's Safe Default progression of the key with only open chords: its barre chords are left out, and other
    open chords of the key are added until it has 3 different chords (D - A - Bm - G -> D - A - G). None if the key
    does not have 3 open chords."""
    prog = [c for c in _paper_fallback(key) if all_open([c])]
    names = {tf.chord_numeral(c, key): c for c in tf.key_chord_names(key, tf.KEY_CHORDS)}
    for numeral in OPEN_ORDER[key.split()[1]]:
        chord = names.get(numeral)
        if len(set(prog)) >= ap.MIN_DISTINCT:
            break
        if chord and chord not in prog and all_open([chord]) and chord_library.in_study(chord):
            prog.append(chord)
    home = tf.key_chord_names(key, tf.KEY_CHORDS)[0]  # a key whose home chord is a barre chord (F, Bm) does not count
    return prog if home in prog and len(set(prog)) >= ap.MIN_DISTINCT else None


def fallback_progression(key):
    """The pipeline's Safe Default progression. It is the paper's, except while an open-chords-only answer is being
    made (OPEN_ONLY), when it leaves out the barre chords."""
    if OPEN_ONLY.get():
        return open_fallback(key) or _paper_fallback(key)
    return _paper_fallback(key)


ap.fallback_progression = fallback_progression  # answer_questions (paper code, unchanged) looks it up here


def open_key(key):
    """The key for an open-chords-only progression: the same key when it has 3 open chords, otherwise the easy key
    of the same mode that has them and shares the most chords (E major -> A major, B minor -> E minor)."""
    if open_fallback(key):
        return key
    minor = key.endswith("minor")
    choices = [k for k in (SAD_DEFAULT_KEYS if minor else DEFAULT_KEYS) if open_fallback(k)]
    old = set(tf.key_chord_names(key, tf.KEY_CHORDS))
    return max(choices, key=lambda k: len(old & set(tf.key_chord_names(k, tf.KEY_CHORDS))))


def easy_mood_key(key, sad):
    """The key for "make it sadder" (or "happier"): the relative key when its chords are easy open chords, otherwise
    the easy key (SAD_DEFAULT_KEYS or DEFAULT_KEYS) that shares the most chords with the old key. E major -> A minor,
    not C# minor, whose chords are all barre chords."""
    choices = SAD_DEFAULT_KEYS if sad else DEFAULT_KEYS
    relative = related_key(key)
    if relative in choices:
        return relative
    old = set(tf.key_chord_names(key, tf.KEY_CHORDS))
    return max(choices, key=lambda k: len(old & set(tf.key_chord_names(k, tf.KEY_CHORDS))))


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


# Version 2: "an 8 chord progression", "20 chords": how many chords the learner asked for
_CHORD_COUNT_RE = re.compile(r"\b(\d{1,2})[- ]chords?\b", re.I)


def length_note(user_text, prog):
    """Version 2: when the learner asked for a number of chords the answer does not have, say so honestly. Beginner
    progressions here have 3 to 8 chords (the training examples)."""
    found = _CHORD_COUNT_RE.search(user_text)
    if not settings.V2 or not found or int(found.group(1)) == len(prog):
        return ""
    return (f"\n\nYou asked for {found.group(1)} chords. My beginner progressions have {ap.PROG_MIN} to {ap.PROG_MAX} "
            f"chords, so this one has {len(prog)}.")


def do_generation(req, model, memory_records, user_text, last=None, **rest):
    if req.must_include:
        return generate_around(req, model, user_text, memory_records=memory_records, **rest)
    key, note = req.key, ""
    if not key:
        for r in memory_records:  # the key the learner has been practising in (session memory)
            k, _ = find_key(r["content"]) if r["memory_type"] == "current_goal" else (None, None)
            if k:
                key, req.key_source = k, "memory"
                break
    if not key and not settings.V2:  # the evaluated version: C major, or A minor for a sad request
        key = "A minor" if req.mood and MOOD_WORDS[req.mood] == "sad" else "C major"
        req.key_source = "default"
    if not key:  # no key named: pick one of the easy beginner keys, so the answer is not always C major
        sad = req.mood and MOOD_WORDS[req.mood] == "sad"  # a sad request should not start in a bright key
        last_key = (last or {}).get("key")
        choices = [k for k in (SAD_DEFAULT_KEYS if sad else DEFAULT_KEYS) if k != last_key]
        key = random.choice(choices)
        req.key_source = "default"
    elif req.mood and req.key_source == "session" and (MOOD_WORDS[req.mood] == "sad") != key.endswith("minor"):
        # "Make it sadder" after a progression in G major: a minor key with easy open chords (E minor here). After a
        # sharp or flat key such as G# major it is an open-chord key too (A minor), and the answer names it.
        old_key, key = key, easy_mood_key(key, MOOD_WORDS[req.mood] == "sad")
        note = f"\n\nYou asked for a {'sadder' if key.endswith('minor') else 'brighter'} sound, so I moved from {old_key} " \
               f"to {key}, a {'minor' if key.endswith('minor') else 'major'} key with easy open chords."
    open_only = wants_open_chords(req, user_text)
    if open_only:  # beginner, easy, sad or "make it easier": only open chords (checked in write_progressions)
        why = "an easier one" if req.easier else "a sad progression for a beginner" if req.mood and \
            MOOD_WORDS[req.mood] == "sad" else "a beginner progression"
        if key != open_key(key):
            old_key, key = key, open_key(key)
            note += f"\n\nYou asked for {why}, so I moved from {old_key} to {key}, where every chord is an open chord."
        elif req.easier:
            note = "\n\nYou asked for an easier one, so this progression uses only open chords."
    last_prog = list((last or {}).get("progression") or []) if req.easier or req.another else []
    item = {"key": key, "question": ap.app_question(key, GENERATION_INSTRUCTION.format(key=key))}
    keep_sevenths, originals = bool(_ASKS_SEVENTHS_RE.search(user_text)), []
    if req.key_follow_up:  # the model cannot follow "how about A major" alone, so it gets the whole request
        user_text = GENERATION_INSTRUCTION.format(key=key)

    def write_progressions(questions, prefixes, attempt):
        texts = [model.progression(q, p) for q, p in zip(questions, prefixes)]
        texts = texts if keep_sevenths else [simplify_written_chords(t, originals) for t in texts]
        texts = [only_study_chords(t) for t in texts]
        if req.another:  # "give me another one": not the same chords again
            texts = [not_the_same(t, last_prog) for t in texts]
        return [only_open_chords(t, last_prog) for t in texts] if open_only else texts

    def write_explanations(questions, attempt):
        # the teacher answers the learner's own message; the checker still reads the question's facts. A wrong shape
        # claim comes back empty, so answer_questions (the paper's code, unchanged) rejects it and tries again.
        texts = []
        for q in questions:
            text = model.explanation(dict(q, instruction=user_text), system=teacher_prompt())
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
    token = OPEN_ONLY.set(open_only)  # the Safe Default of this answer is open chords only too
    try:
        res = ap.answer_questions([item], write_progressions, write_explanations)[0]
    finally:
        OPEN_ONLY.reset(token)
    answer = json.loads(res["answer"])
    report = dict(answer["validation_report"], final_errors=res["final_errors"], schema_errors=res["schema_errors"])
    if open_only:
        report["open_chords_only"] = True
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
    note = mood_note + note + length_note(user_text, prog) + genre_note(user_text, key)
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
        candidate, dropped = drop_wrong_tips(model.explanation(question, system=teacher_prompt()), question["input"], key,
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


def picked_reason(req, last, key, prog):
    """Version 2: "why that one?" right after "What comes after E?" first says why the chosen chord was picked, from
    the theory facts: "I picked A after E because A is the IV chord in E major: the subdominant, ..."."""
    picked = (last or {}).get("picked")
    if not settings.V2 or not picked or len(prog) < 2 or prog[-1] != picked:
        return ""
    if req.explanation_type not in ("why", "role") or (req.focus and req.focus != picked):
        return ""
    if list((last or {}).get("progression") or []) != prog or not tf.in_key(picked, key):
        return ""
    num, _, job = tf.role(picked, key)[:3]
    return f"I picked {picked} after {prog[-2]} because {picked} is the {num} chord in {key}: {job}.\n\n"


def do_explanation(req, model, user_text, last=None, **_):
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
    if settings.V2 and req.topic == "changed_chord":  # "change the third chord"
        old, new = req.term.split(">")
        note += f"\n\nI changed {old} to {new}. Both do the same kind of job in {key}, so the progression still works."
    text, report, retries, status = explain(model, key, prog, user_text)
    report["question_type"] = kind
    text = picked_reason(req, last, key, prog) + text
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


def do_concept(req, user_text="", model=None, **_):
    out = fixed_concept(req, user_text)
    if not settings.V2 or not settings.MODEL_NOTES or model is None:
        return out  # the glossary's or the dictionary's fixed answer, no model (the default)
    if req.subject and not req.concepts:  # "What is a G chord?": a note on top of the dictionary's facts
        chords = [req.subject] + out["related"]
        facts = chord_facts([req.subject]) + (f"; chords that go well with it: {', '.join(out['related'])}"
                                             if out["related"] else "")
        out = with_teacher_note(out, model, user_text, f"FretBot shows them {req.subject} on the fretboard.", facts,
                                chords)
        out["explanation"] = out["text"]  # the chat shows "explanation" for a concept: the note and the chord's facts
        return out
    # a music word: the glossary's meaning first (checked by hand, the same in every answer), then the model's short
    # teacher note about it, checked like a lookup note. If the note fails, the glossary's answer alone is the Safe
    # Default.
    chords = [c for c in dict.fromkeys(tf.CHORD_IN_PROSE_RE.findall(out["explanation"])) if gc.shape(c)]
    facts = f"the meaning, from FretBot's glossary: {out['explanation']}"
    what = "FretBot has already given them the meaning below, so add a short teacher's note about it."
    # the mood words belong to "major and minor"; a capo tip belongs to "capo"
    allowed = tuple(t for t, ids in (("mood", ("major_minor", "relative")), ("capo_tip", ("capo",)))
                    if set(ids) & set(out.get("concept") or [])) + ("no_key_given",)  # a music word may name keys
    note, report = teacher_note(model, user_text, what, facts, chords, req.key, numbers_ok=True,
                                allowed_topics=allowed)
    out["report"] = dict(out["report"], explanation=report)
    if note:
        out["note"] = f"\n\n{note}"  # compose_text puts it after the glossary's meaning
        out["retry_count"] = report["model_tries"] - 1
    elif report["source"] == "model_offline":
        out["no_model"] = True
    else:
        out["status"], out["retry_count"] = "safe_default", max(0, len(report["rejected"]) - 1)
    return out


def fixed_concept(req, user_text=""):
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
        if settings.V2:  # G# C# D# is read in G# major, not Ab major
            key = spelled_like(key, so_far)
        note = f" (I read these chords in {key}.)"
    if settings.V2 and len(req.chords) > len(so_far):  # "What comes after" 9 or more chords: the last 8 are used
        note += f" (I used the last {len(so_far)} chords.)"
    genre, used_memory = req.genre, False
    if not genre:
        genre = memory.preferred_genre(memory_records)
        used_memory = bool(genre)
    genre = genre or "pop"
    question = {"instruction": NEXT_INSTRUCTION.format(genre=genre),
                "input": f"genre: {genre}; section: verse; key: {key}; difficulty: beginner; "
                         f"progression_so_far: {' '.join(so_far)}", "output": ""}
    pred = (model.next_chord(question) or "").strip()
    model_chord, why = pred, None
    if not tf.CHORD_PARTS_RE.match(pred):
        why = "no readable chord"
    elif settings.V2 and not chord_library.in_study(pred):
        why = "outside_60_chords"
    elif settings.V2 and chord_library.chord_sound(pred) == chord_library.chord_sound(so_far[-1]):
        why = "same_as_last_chord"  # "after G# C# D#, play Eb" is D# again under another name
    else:
        problems = m21g.check_progression([pred], key)
        why = problems[0]["check"] if problems else None
    status, source = ("ok", "model") if not why else ("safe_default", "fallback")
    if why:
        chords = tf.key_chord_names(key, tf.KEY_CHORDS)
        dominant = next(c for c in chords if tf.chord_numeral(c, key, seventh=False) in ("V", "v"))
        on_home = so_far[-1] == chords[0]
        if settings.V2:  # Am7 and Fmaj7 are the home chord too, so the Safe Default is not Am after Am7
            on_home = chord_library.chord_sound(plain_chords([so_far[-1]])[0]) == chord_library.chord_sound(chords[0])
        pred = dominant if on_home else chords[0]
    if settings.V2:
        pred = key_spelling(pred, key)
    prog = so_far + [pred]
    # the model also explains the chord it chose, as FretBot's teacher, with the facts of the whole progression
    text, expl_report, retries, expl_status = explain(
        model, key, prog, f"{user_text}\n\nThe next chord is {pred}. Explain why it fits after {' - '.join(so_far)}.")
    report = {"next_chord": {"source": source, "rejected": [why] if why else [], "genre": genre,
                             "genre_from_memory": used_memory},
              "checks": ["chord parse (Music21)", "allowed guitar chord dictionary",
                         "beginner diatonic profile (Music21)"], **expl_report}
    if settings.V2 and why:  # the model's own chord, so a Safe Default can be looked into later
        report["next_chord"]["model_chord"] = model_chord[:20]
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


CHORD_QUESTION_START_CHORDS = ["Em", "Am", "C", "G", "D"]  # the facts when the learner names no chord
CHORD_QUESTION_INSTRUCTION = ("{asked}\n\nAnswer the learner's guitar question as FretBot. If you name a chord, use only "
                              "the chords in the facts.")


def chord_question_facts(req, last):
    """The facts the model gets for a general chord question: the chords of the last answer (or of the message), with
    their shape and level from the dictionary, and the key of the last answer. All of it is computed, not written by
    the model."""
    chords = list(req.chords)
    key = None
    if last and last.get("progression"):
        chords = chords or list(last["progression"])
        key = last.get("key")
    elif last and last.get("chord"):
        chords = chords or [last["chord"]]
    chords = [c for c in dict.fromkeys(chords) if gc.shape(c)] or list(CHORD_QUESTION_START_CHORDS)
    parts = [f"{c}: {gc.shape(c)['type']} chord, level {cl.chord_level(c)}, frets {spell_frets(gc.shape(c)['frets'])}"
             for c in chords[:8]]
    facts = f"chord question; chords: {', '.join(chords)}; " + "; ".join(parts) + f"; {SHAPE_FACTS}"
    if key:
        facts += "; " + tf.add_facts(f"key: {key}; progression: {' - '.join(chords)}")
    return facts, chords, key


def chord_question_problems(text, facts, chords, key):
    """Everything wrong in the model's answer to a general chord question: a chord outside the study's 60 chords, a
    chord that is not in the facts, a wrong open or barre claim, the live chat checks, and with a key the paper's
    checker and Music21."""
    given = {same_chord_name(c) for c in chords}
    roots = {re.match(r"[A-G][#b]?", c).group(0) for c in chords} | {"A"}
    problems = []
    for name in dict.fromkeys(tf.CHORD_IN_PROSE_RE.findall(_STRING_NAME_RE.sub(" ", text))):
        if name in roots:
            continue
        if not chord_library.in_study(name):
            continue  # live_problems names it (outside_60_chords)
        if same_chord_name(name) not in given:
            problems.append({"type": "chord_not_in_facts", "chord": name, "said": "named", "truth": "", "clause": ""})
    problems += live_problems(text, chords)
    if key:
        problems += ap.explanation_problems(text, facts, key)
    return problems


def do_chord_question(req, model, user_text, last=None):
    """A guitar question that no fixed answer fits ("How do I switch chords faster?", "can you show me an easier
    version?"). The model answers as FretBot's teacher with the computed facts, checked sentence by sentence like a
    lookup note (teacher_note); MAX_TRIES tries, and the Safe Default is the old fixed reply with example questions."""
    facts, chords, key = chord_question_facts(req, last)
    facts = facts.split("; ", 2)[2]  # teacher_note adds the "chord question; chords: ..." start itself
    note, report = teacher_note(model, user_text, "Answer their guitar question.", facts, chords, key)
    report = dict(report, route="chord_question")
    if note:
        return {"status": "ok", "key": key, "explanation": note, "text": note, "progression": [], "roman_numerals": [],
                "related": [], "retry_count": report["model_tries"] - 1, "report": {"explanation": report}}
    out = dict(fixed_reply(NOT_SURE_TEXT, {"explanation": report, "topic": "not_sure"}),
               suggestions=guess_questions(user_text, req))
    if report["source"] == "model_offline":
        out["no_model"] = True
    else:
        out["status"], out["retry_count"] = "safe_default", max(0, len(report["rejected"]) - 1)
    return out


# ---- version 2 teacher advice -------------------------------------------------------------------------------------
# The program works out the facts (from the dictionary, the levels and the rule engine); the model explains them as
# the teacher, checked by teacher_note. If every try fails, the Safe Default is the program's own fact sentence.

ADVICE_WHAT = {
    "easier_chord": "The chord is hard for them. Suggest the easier chords in the facts, say they do a similar job "
                    "because they share notes, and say which one to try first.",
    "switch": "They want to change between the two chords faster. Use the facts about which fingers stay or move.",
    "learn_first": "They want to know which chords of the key to learn first. Follow the order in the facts and say "
                   "why the first ones are easier.",
    "why_chord": "Explain why the chord sounds the way it does in the key, using its job in the key from the facts.",
}
NEED_KEY_TEXT = ("Which key or progression do you mean? Tell me the key, like \"What is the job of the V chord in "
                 "G major?\", or ask me for a progression first and then ask about it.")
SOUND_FACTS = {"": "major chords sound bright and happy", "m": "minor chords sound softer and a little sad",
               "7": "seventh chords sound a bit bluesy and want to move on",
               "m7": "minor seventh chords sound soft and smooth", "maj7": "major seventh chords sound dreamy and gentle"}


def chord_pitches(chord):
    return {NOTE_NUMBERS[p.name.replace("-", "b")] for p in m21g.m21_chord(chord).pitches}


NOTE_NUMBERS = chord_library.NOTE_NUMBER


def note_names(chord):
    return list(dict.fromkeys(p.name.replace("-", "b") for p in m21g.m21_chord(chord).pitches))


def easier_chords(chord, key=None, limit=3):
    """Chords of the 60 that are easier (a lower level, or open when the chord is a barre chord) and share at least 2 notes with the chord, so they can do a
    similar job. With a key, only chords of that key. Most shared notes first, then the easiest."""
    level, pitches = cl.chord_level(chord), chord_pitches(chord)
    hard_shape = gc.shape(chord)["type"] != "open"  # a barre chord: an open chord of the same level is easier too
    in_key = set(tf.key_chord_names(key, tf.KEY_CHORDS)) if key else None
    found = []
    for c in chord_library.VOCABULARY:
        easier = cl.chord_level(c) < level or (hard_shape and gc.shape(c)["type"] == "open")
        if c == chord or not easier or "/" in c:
            continue
        if in_key is not None and c not in in_key:
            continue
        shared = len(pitches & chord_pitches(c))
        if shared >= 2:
            same_root = chord_root(c) == chord_root(chord) and shared >= 3  # Bm7 for Bm, not B7
            # the same root first (Bm -> Bm7), then plain chords before 7th chords, then the most shared notes
            plain = (tf.CHORD_PARTS_RE.match(c).group(2) or "") in ("", "m")
            found.append((not same_root, not plain, -shared, cl.chord_level(c), c))
    return [f[-1] for f in sorted(found)[:limit]]


def chord_root(chord):
    return re.match(r"[A-G][#b]?", chord).group(0)


def shape_words(chord):
    s = gc.shape(chord)
    return f"{chord} ({s['type']} chord, level {cl.chord_level(chord)}, frets {spell_frets(s['frets'])})"


def finger_moves(a, b):
    """(fingers that stay, sentence) for changing from chord a to chord b, from the chord library's fingering."""
    fa, fb = chord_library.chord_entry(a), chord_library.chord_entry(b)
    stay = [i for i in range(6) if fa["fingers"][i] > 0 and fa["fingers"][i] == fb["fingers"][i]
            and fa["fingerNumbers"][i] == fb["fingerNumbers"][i]]
    if stay:
        words = "; ".join(f"your {FINGER_NAMES[fa['fingerNumbers'][i]]} stays on the {STRING_NAMES[i]} string, fret "
                          f"{fa['fingers'][i]}" for i in stay)
        return stay, f"From {a} to {b}, {words}. Keep it pressed down and move only the other fingers."
    return stay, (f"From {a} to {b}, no finger stays in the same place, so lift all your fingers together and put "
                  f"them down as one shape.")


def advice_facts(req, last):
    """(facts, chords for the check, key, the program's own fact text) for one kind of teacher advice."""
    key = req.key or (last or {}).get("key")
    if req.advice == "easier_chord":
        chord = req.chords[0]
        options = easier_chords(chord, key) or easier_chords(chord)
        chords = [chord] + options
        if options:
            fixed = (f"{chord} is a level {cl.chord_level(chord)} chord. Easier chords that share notes with it: "
                     + "; ".join(f"{c} (shares {ap._join(sorted(set(note_names(c)) & set(note_names(chord))))})"
                                 for c in options) + f". Try {options[0]} first.")
        else:
            fixed = f"{chord} is already one of the easiest chords in my list, so keep practising it slowly."
        facts = f"hard chord: {shape_words(chord)}; easier chords with shared notes: " + \
            "; ".join(f"{shape_words(c)}, notes {', '.join(note_names(c))}" for c in options)
        # the key goes to the checks only when every chord is in it
        check_key = key if key and all(c in tf.key_chord_names(key, tf.KEY_CHORDS) for c in chords) else None
        return facts, chords, check_key, fixed
    if req.advice == "switch":
        a, b = req.chords[:2]
        _, moves = finger_moves(a, b)
        facts = f"from {shape_words(a)}; to {shape_words(b)}; {moves}"
        fixed = f"{moves} Practise the change slowly, 10 times in a row, then speed up."
        return facts, [a, b], None, fixed
    if req.advice == "learn_first":
        chords = [c for c in tf.key_chord_names(key, tf.KEY_CHORDS) if chord_library.in_study(c)]
        chords.sort(key=lambda c: (cl.chord_level(c), gc.shape(c)["type"] != "open"))
        order = ", ".join(f"{c} (level {cl.chord_level(c)}, {gc.shape(c)['type']})" for c in chords)
        facts = f"the chords of {key} from easiest to hardest: {order}; " + \
            tf.add_facts(f"key: {key}; progression: {' - '.join(chords)}")
        fixed = f"Learn the chords of {key} in this order, from easiest to hardest: {ap._join(chords)}."
        return facts, chords, key, fixed
    chord = req.chords[0]  # why_chord
    q = tf.CHORD_PARTS_RE.match(chord).group(2) or ""
    facts = tf.add_facts(f"key: {key}; progression: {chord}") + f"; {chord} is a {chord_name(chord)} chord, made of " \
        f"{ap._join(note_names(chord))}; {SOUND_FACTS[q]}"
    numeral = m21g.roman_numerals([chord], key)[0] if chord in tf.key_chord_names(key, tf.KEY_CHORDS) else None
    fixed = f"In {key}, {chord} is the {numeral} chord. {SOUND_FACTS[q].capitalize()}." if numeral else \
        f"{chord} is not one of the chords of {key}. {SOUND_FACTS[q].capitalize()}."
    if settings.V2 and not numeral:  # say what the chord does instead: its numeral and job from the theory code
        num, _, job, _, _ = tf.role(chord, key)
        fixed = (f"{chord} is not one of the chords of {key} ({ap._join(tf.key_chord_names(key, tf.KEY_CHORDS))}). "
                 f"When it is used in {key}, it is the {num} chord, from outside the key: {tf.strip_outside(job)}.")
    return facts, [chord], key, fixed


def do_advice(req, model, user_text, last=None):
    """Version 2 teacher advice ("Bm is too hard", "How do I switch from G to C faster?", "Which chords in G major
    should I learn first?", "Why does Em sound sad in G major?"): the model explains the computed facts, checked by
    teacher_note. The program's fact sentence always comes after, so the answer is never wrong about the chords."""
    if req.advice == "need_key":
        return fixed_reply(NEED_KEY_TEXT, {"source": "fixed text", "advice": "need_key"})
    facts, chords, key, fixed = advice_facts(req, last)
    if req.advice == "why_chord" and not tf.in_key(chords[0], key):  # the model got these wrong in the stress test
        return dict(fixed_reply(fixed, {"source": "theory", "advice": "why_chord"}), key=key, progression=chords)
    note, report = teacher_note(model, user_text, ADVICE_WHAT[req.advice], facts, chords, key)
    report = dict(report, route="advice", advice=req.advice)
    show = chords[1:] if req.advice == "easier_chord" and len(chords) > 1 else chords
    text = f"{note}\n\n{fixed}" if note else fixed
    out = {"status": "ok" if note else "safe_default", "key": key, "explanation": text, "text": text,
           "progression": show, "roman_numerals": [], "related": show[1:], "retry_count": report["model_tries"] - 1,
           "report": {"explanation": report}}
    if not note and report["source"] == "model_offline":
        out["status"], out["no_model"] = "ok", True
    elif not note:
        out["retry_count"] = max(0, len(report["rejected"]) - 1)
    return out


def outside_list_reply(chord):
    """Version 2: a chord outside the study's 60 chords gets a short fixed reply and the nearest chord of the list,
    shown on the fretboard. No model."""
    near = chord_library.nearest_study_chord(chord)
    report = {"source": "fixed text", "outside_60_chords": chord, "nearest": near}
    if not near:
        return fixed_reply(f"{chord} isn't in my beginner list of 60 chords, so I can't teach it yet. Ask me "
                           "\"Show me all the chords\" to see the chords I can show you.", report)
    text = (f"{chord} isn't in my beginner list of 60 chords. The closest chord in the list is {near}, so let's use "
            f"that one. It's on the fretboard now. Ask me \"Show me {near}\" to see how to play it.")
    return dict(fixed_reply(text, report), progression=[near], related=related_chords(near),
                suggestions=[f"Show me {near}"])


START_BARRE_TEXT = ("You can, but barre chords are harder at the start: one finger has to press several strings "
                    "at once, and that needs hand strength you build over time. Most beginners start with the open "
                    "chords Em, Am, C, G and D (Level 1), then move on to barre chords. Good first barre chords are "
                    "the small F (x x 3 2 1 1, Level 2) and then Bm (x 2 4 4 3 2, Level 3). Tip: press close to the "
                    "fret and roll your first finger a little onto its side.")
SCOPE_TOPICS = {"other_instrument": OTHER_INSTRUMENT_TEXT, "history": HISTORY_TEXT, "lyrics": LYRICS_TEXT,
                "song": SONG_TEXT, "theory_circle": CIRCLE_TEXT, "start_barre": START_BARRE_TEXT}


def transpose(chord, steps):
    """The chord moved up by half steps, spelled with sharps: G up 2 -> A, Em up 2 -> F#m."""
    root, q, bass = tf.CHORD_PARTS_RE.match(chord).groups()
    new = tf.SHARP_SPELLING[(tf.PITCH_CLASS[root] + steps) % 12] + (q or "")
    return new + (f"/{tf.SHARP_SPELLING[(tf.PITCH_CLASS[bass] + steps) % 12]}" if bass else "")


def theory_reply(req):
    """Version 2: theory questions with an answer worked out by the program (parallel keys, capo, modulation,
    secondary dominants). No model."""
    report = {"source": "theory", "topic": req.topic}
    if req.topic == "theory_parallel":
        tonic, mode = req.key.split()
        other = "minor" if req.term == "minor" else "major"
        target = f"{tonic} {other}"
        if target == req.key:
            text = f"{req.key} is already a {other} key. Its parallel {'major' if other == 'minor' else 'minor'} is " \
                   f"{tonic} {'major' if other == 'minor' else 'minor'}."
        else:
            chords = [c for c in tf.key_chord_names(target, tf.KEY_CHORDS)]
            text = (f"The parallel {other} of {req.key} is {target}. It has the same home note, {tonic}, but other notes, "
                    f"so its chords are different: {ap._join(list(dict.fromkeys(chords)))}. The relative "
                    f"{other} key is the one that shares the notes instead: for {req.key} it is {related_key(req.key)}.")
        return dict(fixed_reply(text, report), key=req.key)
    if req.topic == "theory_capo":
        shape, fret = req.chords[0], int(req.numeral)
        sounds = transpose(shape, fret)
        key = chord_key(sounds)
        examples = [c for c in tf.key_chord_names(chord_key(shape), tf.KEY_CHORDS)[:4]]
        pairs = ", ".join(f"{c} sounds as {transpose(c, fret)}" for c in examples)
        text = (f"With a capo on fret {fret}, every shape sounds {fret} half steps higher. So {shape} shapes put you in "
                f"{key}: {pairs}. You keep the easy fingers and the song is higher.")
        return dict(fixed_reply(text, report), key=key)
    if req.topic == "theory_modulation":
        if len(req.chords) == 2 or req.key:
            new_home = req.key or chord_key(req.chords[1])
            pivot = numeral_chord("V", new_home)
            text = (f"Modulation means moving to a new key, so a new chord becomes home. To move to {new_home}, play its "
                    f"V chord, {pivot}, and then land on {new_home.split()[0]}{'m' if new_home.endswith('minor') else ''}. "
                    f"{pivot} pulls strongly to the new home, so the ear accepts the change.")
        else:
            text = ("Modulation means moving to a new key in the middle of a piece, so a new chord becomes home. The "
                    "easy way: play the V chord of the new key, then land on its home chord. Ask me, for example, "
                    "\"How do I modulate from C to G?\"")
        return fixed_reply(text, report)
    if req.topic == "theory_secondary":
        text = ("A secondary dominant is the V chord of a chord that is not home. It borrows the pull of a V chord to "
                "lead strongly into another chord of the key.")
        if req.chords and req.key:
            chord = req.chords[0]
            root, q, _ = tf.CHORD_PARTS_RE.match(chord).groups()
            target_root = tf.SHARP_SPELLING[(tf.PITCH_CLASS[root] - 7) % 12]
            targets = [c for c in tf.key_chord_names(req.key, tf.KEY_CHORDS)
                       if chord_library.chord_sound(c.rstrip("m")) == chord_library.chord_sound(target_root)]
            if (q or "") in ("", "7") and targets and not tf.in_key(chord, req.key):
                target = targets[0]
                text += (f" Yes, {chord} is one in {req.key}: it is the V of {target} (the "
                         f"{tf.chord_numeral(target, req.key)} chord). {chord} is not in {req.key}, but it leads "
                         f"strongly to {target}.")
            elif tf.in_key(chord, req.key):
                text += f" {chord} is already a chord of {req.key} (its {tf.chord_numeral(chord, req.key)}), so it " \
                        "is not a secondary dominant there."
            else:
                text += f" {chord} is not a secondary dominant in {req.key}."
        return fixed_reply(text, report)
    return fixed_reply(NOT_SURE_TEXT, report)


def numeral_of_key_reply(req):
    """Version 2: "What is the V of G?", "What is the bVII in D?", "chord number 5 in G": the chord from the theory
    code, no model. A wrong claim in the question ("Bm is the V of G") is corrected first."""
    key, numeral = req.key, req.numeral
    chord = numeral_chord(numeral, key)
    plain = re.sub(r"(maj7|7)$", "", numeral).rstrip("°")
    if (plain, key.split()[1]) in (("vii", "major"), ("ii", "minor")):
        chord = None  # this step of the scale makes a diminished chord, not a minor one
    if chord is None:  # the 7th step of a major key (or the 2nd of a minor key) makes a diminished chord
        root = tf.CHORD_PARTS_RE.match(numeral_chord(plain, key)).group(1)
        return fixed_reply(f"In {key}, the {plain} chord is {root}dim ({root} diminished). Diminished chords are not in my list "
                           "of 60 beginner chords, so I don't teach it yet.", {"source": "theory", "numeral": numeral})
    job = tf.role(chord, key)[2]
    inside = tf.in_key(chord, key)
    text = f"In {key}, the {numeral} chord is {chord}: {job}." if inside else         f"In {key}, the {numeral} chord is {chord}. It is outside the key: {tf.strip_outside(job)}."
    if req.chords:
        said = req.chords[0]
        if chord_library.chord_sound(said) == chord_library.chord_sound(chord):
            text = f"Yes. {text}"
        elif chord_library.chord_sound(said) != chord_library.chord_sound(chord):
            actual = tf.chord_numeral(said, key)
            where = f"In {key}, {said} is the {actual} chord." if tf.in_key(said, key) else f"{said} is not in {key}."
            text = f"Not quite: {said} is not the {numeral} of {key}. {where} {text}"
    report = {"source": "theory", "numeral": numeral, "chord": chord}
    if not chord_library.in_study(chord):
        near = chord_library.nearest_study_chord(chord)
        text += f" {chord} is not in my list of 60 chords" + (f", so try {near} instead." if near else ".")
        return dict(fixed_reply(text, report), key=key)
    others = [c for c in tf.key_chord_names(key, tf.KEY_CHORDS) if c != chord and chord_library.in_study(c)][:3]
    return dict(fixed_reply(text, report), key=key, progression=[chord], related=others, display=chord,
                intent="concept")


def do_help(req, user_text="", model=None, last=None, **_):
    """A greeting or a guitar message with no task: a fixed welcome, no model. A chord outside the beginner dictionary
    ("Cadd9") gets the simple chord on the same root instead."""
    if req.topic == "english_only":
        return fixed_reply(ENGLISH_ONLY_TEXT, {"source": "fixed text", "topic": "english_only"})
    if req.topic == "unreadable":
        return fixed_reply(UNREADABLE_TEXT, {"source": "fixed text", "topic": "unreadable", "junk": req.junk})
    if settings.V2 and req.topic in SCOPE_TOPICS:
        text = SCOPE_TOPICS[req.topic].format(term=req.term)
        return fixed_reply(text, {"source": "fixed text", "topic": req.topic})
    if settings.V2 and req.topic and req.topic.startswith("theory_"):
        return theory_reply(req)
    if req.topic == "check_playing" and settings.V2:
        return fixed_reply(CHECK_PLAYING_TEXT, {"source": "fixed text", "topic": "check_playing"})
    if req.topic == "start":
        return fixed_reply(START_TEXT, {"source": "fixed text", "topic": "start"})
    if req.topic == "confused":
        return fixed_reply(CONFUSED_TEXT, {"source": "fixed text", "topic": "confused"})
    if req.topic == "unknown_term":
        known = suggestions_for(req.term)
        text = (f"I don't know \"{req.term}\" yet, and I don't want to guess. Here are some words I can explain: "
                f"{ap._join(known)}. Try asking \"What is a {known[0]}?\"")
        return fixed_reply(text, {"source": "fixed text", "topic": "unknown_term"})
    if req.unsupported and settings.V2:
        return outside_list_reply(req.unsupported[0])
    if req.advice == "numeral_of_key" and settings.V2:
        return numeral_of_key_reply(req)
    if req.advice == "no_such_chord" and settings.V2:
        text = (f"Your last progression has only {len(req.chords)} chords: {' – '.join(req.chords)}. "
                "Ask me about one of them, for example \"What is the second chord?\"")
        return fixed_reply(text, {"source": "fixed text", "topic": "no_such_chord"})
    if req.advice and settings.V2 and model is not None:
        return do_advice(req, model, user_text, last)
    if not req.unsupported:
        if is_pure_greeting(user_text):
            return fixed_reply(WELCOME_TEXT, {"source": "fixed text"})
        # a mistyped word ("chrod") gets the "Did you mean" buttons: the guess is surer than the model's answer
        if settings.V2 and model is not None and not misspelled_music_words(user_text):
            return do_chord_question(req, model, user_text, last)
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


# Version 2: the same first lines in a calmer, professional teacher's tone (no "Nice choice!" or "Great idea!").
V2_OPENINGS = (("Nice choice! ", ""), ("Good thinking! ", ""), ("Great idea! ", ""),
               ("Good question! Let's keep it simple.", "Here is a simple explanation."),
               ("Good question! Let's see what", "Let's look at what"))


def opening(intent, out, req):
    """FretBot's first line, written by the program, in the tone of the running version."""
    line = opening_line(intent, out, req)
    if settings.V2:
        for old, new in V2_OPENINGS:
            line = line.replace(old, new)
        if intent == "progression_generation" and line.startswith("Here's a good one to start with in "):
            line = f"Here is a beginner progression in {out['key']}."
        if intent == "next_chord":
            line = f"After {' – '.join((out.get('progression') or [])[:-1])}, a good next chord is {out['progression'][-1]}."
        line = line[:1].upper() + line[1:]
    return line


def opening_line(intent, out, req):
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
    if settings.V2 and req.intent not in ("out_of_scope", "learner_note"):
        named = req.chords + req.must_include + ([req.subject] if req.subject else [])
        outside = [c for c in named if not chord_library.in_study(c)]
        if outside:  # "Show me Ebm7": not in the 60, so the nearest chord of the list instead
            req.intent, req.unsupported, req.chords = "help", outside, []
    model = Guarded(engine, context, on_event)
    t = time.perf_counter()
    out = HANDLERS[req.intent](req, model=model, memory_records=records, memory=memory, saved=saved,
                               user_text=body.user_prompt, last=last)
    skipped = [j for j in req.junk if re.search(r"[A-G0-9]", j)] if settings.V2 else []
    if skipped and req.intent != "help" and out.get("explanation") is not None:  # "explain $#G D Em C": say what was left out
        out = dict(out, note=out.get("note", "") + f"\n\n(I left out {', '.join(skipped)} because I can't read it as "
                                                   "a chord name. Chord names are written like G, Am, C#m or D/F#.)")
    if settings.V2 and req.also_show and out.get("progression"):  # "Show me C and give me a progression in D"
        out = dict(out, note=out.get("note", "") + f"\n\nYou also asked to see {req.also_show}: tap it below to see "
                                                   "how to play it.",
                   related=[req.also_show] + [c for c in out["progression"] if c != req.also_show])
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
    if settings.V2 and remembered and intent == "next_chord" and display:
        remembered["picked"] = display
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
