"""Reads a learner's message with rules: the intent, the key, the genre and the chords (the "intent-aware" part of
the platform). The model is never asked to classify a request; it only writes the chords and explanations of the
request the program has read.

Intents (version 1):
  chord_lookup             "Show me a C chord", "How do I play Bm?"        -> the chord dictionary, no model
  progression_generation   "Give me a progression in G major"              -> the evaluated two-step pipeline
  progression_explanation  "Explain C G Am F", "Why does it sound sad?"    -> the explanation step, facts + checker
  next_chord               "What comes after C G Am?"                      -> the Stage 1 next-chord question
  concept                  "What is an A minor?", "What does home mean?"   -> friendly.py's rule-written answers
  learner_note             "I know G, C and D", "I like country"           -> saved to session memory, no model
  help                     greetings and anything else                     -> a fixed help text
"""

# =====================================================================================================
# PLAIN-ENGLISH GUIDE
# -----------------------------------------------------------------------------------------------------
#   find_key()     "in G major", "A minor", "key of Em", "in D" -> "G major" / "A minor" / "E minor" / "D major"
#   find_chords()  the chord names of the message that are in the guitar dictionary (93 beginner chords)
#   infer_key()    the key that holds most of a progression's chords (when the learner names no key)
#   read_request() all of it -> a Request: the intent and everything the answer needs
# =====================================================================================================

import re
from dataclasses import dataclass, field

import settings  # noqa: F401  (puts model_code/ on the import path first)

import guitar_chords as gc
import theory_facts as tf

INTENTS = ("chord_lookup", "progression_generation", "progression_explanation", "next_chord", "concept", "learner_note",
           "help")
GENRES = ("pop", "rock", "country")
EXPLANATION_TYPES = ("function", "steps", "why", "role", "numeral")

NUMERAL = r"(?:b|#)?(?:VII|VI|IV|V|III|II|I|vii|vi|iv|v|iii|ii|i)(?:maj7|7)?"
_KEY_WORD_RE = re.compile(r"(?<![A-Za-z0-9#/])([A-Ga-g])(#|b|-sharp| sharp|-flat| flat)?\s?(major|minor|maj|min)\b",
                          re.I)
_KEY_SHORT_RE = re.compile(r"\b(?:in|key of|key)\s+(?:the\s+key\s+of\s+)?([A-G][#b]?)(m)?(?![A-Za-z0-9#/])")
_NUMERAL_SEQ_RE = re.compile(rf"(?<![A-Za-z#]){NUMERAL}(?:\s*[-–—,]\s*{NUMERAL})+(?![A-Za-z0-9])")
_NUMERAL_ASK_RE = re.compile(rf"(?:\bnumeral\s+|\b(?:does|is)\s+(?:the\s+)?)({NUMERAL})(?![A-Za-z0-9])"
                             rf"|(?<![A-Za-z#])({NUMERAL})\s+(?:chord\s+)?(?:mean|stand|refer|point)")
_UNSUPPORTED_RE = re.compile(r"(?<![A-Za-z0-9#/])[A-G][#b]?(?:m|maj)?(?:add\d+|sus\d?|dim7?|aug|m7b5|6|9|11|13|°|\+)"
                             r"(?![A-Za-z0-9])")
_FOCUS_RE = re.compile(rf"(?:role of|purpose of|function of|job of|what does|why is|why does this progression include"
                       rf"|what part does|how does|what is)\s+(?:the\s+)?({tf.CHORD})(?:\s+chord)?\b"
                       rf"(?=\s+(?:do|play|mean|used|fit|work|add|chord|in|here|$)|[?.!,]|$)")

_HELP_RE = re.compile(r"^\s*(?:hi|hello|hey|hola|good (?:morning|afternoon|evening)|help|what can you do|thanks?|"
                      r"thank you)\b", re.I)
_NEXT_RE = re.compile(r"\b(?:next chord|what comes (?:next|after)|comes next|what (?:chord )?(?:should|could|would|can)"
                      r" (?:come|go|follow)|follows?|after|predict|continue)\b", re.I)
_EXPLAIN_RE = re.compile(r"\b(?:explain|why|what job|jobs?|function|role|analy[sz]e|analysis|step[- ]by[- ]step|"
                         r"break (?:it|this|these|that)? ?down|what does|mean|how do these|how does|sounds?|feel|mood|"
                         r"theory|harmon\w*|purpose|work together)\b", re.I)
_PROGRESSION_RE = re.compile(r"\b(?:progressions?|chords? for|song|give me|suggest|recommend|generate|create|make|"
                             r"practi[cs]e|write|compose|go (?:well )?together)\b", re.I)
_LOOKUP_RE = re.compile(r"\b(?:show|how (?:do|to|can|would|should) (?:i |you )?play|how is .{1,20} played|finger\w*|"
                        r"shapes?|diagram|display|look like|play the)\b", re.I)
_STATEMENT_RE = re.compile(r"\bI(?:'m| am| know| can play| already play| have learned| learned| like| love| prefer|"
                           r" enjoy| mostly play| can't| cannot| can not| don't| want| would like| need)\b")
_THIS_RE = re.compile(r"\b(?:it|this|that|these|those|them)\b", re.I)
# concept questions ("What is a chord?", "What does 'relative to home' mean?"): answered by friendly.py's rule texts
CONCEPTS = (  # (id, pattern); the order is the order of the answers
    ("home", r"relative to home|place relative|home chord|\bhome\b|\btonic\b|comes? to rest|\bresol(?:ve|ution)"),
    ("tension", r"\btension\b|\bdominant\b|lean forward|wants? to (?:go|resolve)|\bpulls?\b"),
    ("away", r"subdominant|moves? away|away from home|pre-?dominant"),
    ("color", r"\bcolou?r\b|submediant|relative (?:minor|major)|subtonic|\bmediant\b"),
    ("outside", r"borrowed|outside (?:of )?the key|chromatic"),
    ("numerals", r"roman numerals?|\bnumerals?\b|the (?:numbers|letters) (?:in|after)|\(i\b|\(I\b"),
    ("progression", r"what(?:'s|s| is| are)(?: a| the)? (?:chord )?progressions?\b|progressions? mean"),
    ("key", r"what(?:'s|s| is| does)(?: a| the)? key\b|what key means|\bkeys? mean"),
    ("major_minor", r"(?:minor|major) chords?\b(?! progression)|difference between (?:a )?(?:major|minor)"),
    ("chord", r"what(?:'s|s| is| are)(?: a)? chords?\b(?! progression)"),
    ("barre", r"\bbarre|\bbar chords?"),
    ("open", r"\bopen (?:chord|shape|string)s?"),
    ("seventh", r"\bseventh|\b7th\b|\b7 chords?"),
    ("scale", r"\bscales?\b"),
)
_CONCEPT_RES = [(cid, re.compile(rx, re.I)) for cid, rx in CONCEPTS]
_ASK_RE = re.compile(r"\b(?:what|whats|explain|meaning|means?|define|definition|tell me about|don'?t (?:know|understand|"
                     r"get)|do not (?:know|understand|get)|confus\w*|simpl\w*|why)\b|\?", re.I)
_GENERATE_RE = re.compile(r"\b(?:give me|suggest|recommend|generate|create|make me|write|compose)\b", re.I)
_SUBJECT_RE = re.compile(r"\b[Ww]hat(?:'s|s| is| are| does)\s+(?:an?\s+|the\s+)?"  # "A minor" before the chord "A"
                         rf"(?:([A-G])(#|b|-sharp| sharp|-flat| flat)?\s?(major|minor)\b|({tf.CHORD})(?![A-Za-z0-9#/]))")
_STEPS_RE = re.compile(r"step[- ]by[- ]step|\bsteps?\b|one step|walk me through", re.I)
_WHY_RE = re.compile(r"\bwhy\b|\bsounds?\b|\bfeel\w*|\bmood\b", re.I)


@dataclass
class Request:
    intent: str
    key: str | None = None
    key_source: str = "none"            # text / request / inferred / session / memory / default / none
    genre: str | None = None
    chords: list[str] = field(default_factory=list)
    focus: str | None = None            # the one chord a question is about
    numeral: str | None = None
    explanation_type: str = "function"
    unsupported: list[str] = field(default_factory=list)
    uses_last: bool = False             # "explain it": the progression of the previous answer
    concepts: list[str] = field(default_factory=list)  # CONCEPTS ids the message asks about
    subject: str | None = None          # "What is an A minor?" -> "Am" (the chord asked about)
    subject_key: str | None = None      # ... and "A minor" when it was named like a key


def normalize(text):
    return text.replace("♯", "#").replace("♭", "b").replace("–", "-").replace("—", "-").strip()


def _key_name(root, acc, mode):
    acc = {"": "", "#": "#", "b": "b"}.get(
        (acc or "").strip().lower().replace("-", "").replace("sharp", "#").replace("flat", "b"), "")
    mode = "minor" if mode.lower().startswith("min") or mode == "m" else "major"
    name = f"{root.upper()}{acc} {mode}"
    return name if f"{root.upper()}{acc}" in tf.PITCH_CLASS else None


def find_keys(text):
    """Every key the text names, in order: [(key name, (start, end) of the words)]. "A minor" named twice is two
    entries, so none of its letters is later read as the chord A."""
    hits = [(_key_name(m.group(1), m.group(2), m.group(3)), m.span()) for m in _KEY_WORD_RE.finditer(text)]
    taken = [s for _, s in hits]
    for m in _KEY_SHORT_RE.finditer(text):
        if not any(a < m.end() and m.start() < b for a, b in taken):
            hits.append((_key_name(m.group(1)[0], m.group(1)[1:], "minor" if m.group(2) else "major"), m.span()))
    return sorted([h for h in hits if h[0]], key=lambda h: h[1][0])


def find_key(text):
    """(key name, (start, end) of the words that named it) of the first key in the text, or (None, None)."""
    keys = find_keys(text)
    return keys[0] if keys else (None, None)


def without_keys(text, keys):
    """The text with every key phrase blanked out (same length, so positions stay valid)."""
    for _, (a, b) in keys:
        text = text[:a] + " " * (b - a) + text[b:]
    return text


def find_concepts(text):
    return [cid for cid, rx in _CONCEPT_RES if rx.search(text)]


def find_subject(text):
    """("Am", "A minor") for "What is an A minor?", ("C", None) for "What is a C chord?", else (None, None)."""
    m = _SUBJECT_RE.search(text)
    if not m:
        return None, None
    if m.group(4):
        return (m.group(4), None) if gc.shape(m.group(4)) else (None, None)
    key = _key_name(m.group(1), m.group(2), m.group(3))
    if not key:
        return None, None
    chord = tf.key_chord_names(key, tf.KEY_CHORDS)[0]
    return (chord, key) if gc.shape(chord) else (None, None)


def find_genre(text):
    m = re.search(r"\b(pop|rock|country)\b", text, re.I)
    return m.group(1).lower() if m else None


def find_chords(text):
    """The dictionary chords named in the text, in order. A capital A that starts a sentence ("A good progression")
    and the note names of strings ("the E string") are not chords."""
    out = []
    for m in tf.CHORD_RE.finditer(text):
        name, before, after = m.group(0), text[:m.start()], text[m.end():]
        if name == "A" and re.search(r"(?:^|[.!?]\s+)$", before) and re.match(r"\s+[a-z]", after) \
                and not re.match(r"\s+chord\b", after):
            continue
        if re.match(r"\s+strings?\b", after):
            continue
        if gc.shape(name):
            out.append(name)
    return out


def numerals_to_chords(seq, key):
    """'I - V - vi - IV' in G major -> ['G', 'D', 'Em', 'C'] (diatonic numerals only; None if one is not)."""
    names = {tf.chord_numeral(c, key): c for c in
             tf.key_chord_names(key, tf.KEY_CHORDS) + tf.key_chord_names(key, tf.KEY_SEVENTHS)}
    chords = [names.get(n.strip()) for n in re.split(r"\s*[-,]\s*", seq)]
    return chords if all(chords) else None


MAJOR_TONICS = ("C", "G", "D", "A", "E", "B", "F#", "Db", "Ab", "Eb", "Bb", "F")
MINOR_TONICS = ("A", "E", "B", "F#", "C#", "G#", "Eb", "Bb", "F", "C", "G", "D")


def infer_key(chords):
    """The key holding the most chords; ties go to the key whose tonic chord opens the progression, then ends it,
    then to the mode of the first chord."""
    first_minor = bool(re.match(r"^[A-G][#b]?m(?!aj)", chords[0]))

    def score(key):
        tonic = tf.key_chord_names(key, tf.KEY_CHORDS)[0]
        same = lambda c: tf.PITCH_CLASS[tf.CHORD_PARTS_RE.match(c).group(1)] == tf.PITCH_CLASS[tonic.rstrip("m")] \
            and (c.rstrip("7").endswith("m") and "maj" not in c) == tonic.endswith("m")  # noqa: E731
        return (sum(tf.in_key(c, key) for c in chords), same(chords[0]), same(chords[-1]),
                key.endswith("minor") == first_minor)

    keys = [f"{t} major" for t in MAJOR_TONICS] + [f"{t} minor" for t in MINOR_TONICS]
    return max(keys, key=score)


def read_request(text, last=None, task_type=None, key=None, genre=None):
    """last: the previous answer of the session ({"key", "progression"}) or None. task_type, key, genre: optional
    fields of the API request; they win over what the text says."""
    t = normalize(text)
    keys = find_keys(t)
    found_key = keys[0][0] if keys else None
    chord_text = without_keys(t, keys)
    chords = find_chords(chord_text)
    req = Request(intent="help", genre=genre or find_genre(t), unsupported=_UNSUPPORTED_RE.findall(t))
    req.concepts = find_concepts(t)
    req.subject, req.subject_key = find_subject(t)
    if key:
        req.key, req.key_source = key, "request"
    elif found_key:
        req.key, req.key_source = found_key, "text"

    seq = _NUMERAL_SEQ_RE.search(chord_text)
    if seq and not chords and req.key:
        chords = numerals_to_chords(seq.group(0), req.key) or []
    ask = _NUMERAL_ASK_RE.search(chord_text)
    numeral = (ask.group(1) or ask.group(2)) if ask else None
    if numeral == "I" and ask and re.match(r"\s+(?:am|have|want|know|can|need|like)\b", chord_text[ask.end():]):
        numeral = None  # "What is I am ..." - the pronoun, not the numeral
    focus = _FOCUS_RE.search(chord_text)
    req.focus = focus.group(1) if focus and gc.shape(focus.group(1)) else None

    nxt, explain, prog_words = _NEXT_RE.search(t), _EXPLAIN_RE.search(t), _PROGRESSION_RE.search(t)
    lookup = _LOOKUP_RE.search(t)
    has_last = bool(last and last.get("progression"))
    if task_type:
        req.intent = task_type
    elif _HELP_RE.match(t) and not chords and not req.key:
        req.intent = "help"
    elif _STATEMENT_RE.search(t) and not (nxt or explain or prog_words or lookup or "?" in t):
        req.intent = "learner_note"
    elif lookup and not prog_words and not chords and found_key:
        tonic = tf.key_chord_names(found_key, tf.KEY_CHORDS)[0]  # "How do I play G major?" -> the G chord
        req.intent, chords, req.key, req.key_source = "chord_lookup", [tonic], None, "none"
    elif nxt and (chords or has_last):
        req.intent = "next_chord"
    elif numeral and req.key and len(chords) < 2:
        req.intent, req.numeral, req.explanation_type = "progression_explanation", numeral, "numeral"
    elif (req.concepts or req.subject) and _ASK_RE.search(t) and len(chords) < 2 and not _GENERATE_RE.search(t) \
            and not (has_last and req.subject in last["progression"] and not req.subject_key):  # "What does Em do here?"
        req.intent = "concept"  # "What is an A minor?", "What does 'relative to home' mean?"
        if req.subject_key and req.key_source == "text":
            req.key = req.subject_key
    elif len(chords) >= 2:
        req.intent = "progression_explanation"
    elif len(chords) == 1:
        if explain and has_last and chords[0] in last["progression"]:
            req.intent, req.focus, req.uses_last = "progression_explanation", chords[0], True
        else:
            req.intent = "chord_lookup"
    elif explain and has_last and (_THIS_RE.search(t) or not prog_words):
        req.intent, req.uses_last = "progression_explanation", True
    elif prog_words or req.key:
        req.intent = "progression_generation"

    if req.intent == "next_chord" and not chords and has_last:
        req.uses_last = True
    if req.intent == "progression_explanation" and req.explanation_type != "numeral":
        if req.focus:
            after = find_chords(chord_text[focus.end():]) if focus else []
            if len(after) >= 2:
                chords = after
            req.explanation_type = "role"
        elif _STEPS_RE.search(t):
            req.explanation_type = "steps"
        elif _WHY_RE.search(t):
            req.explanation_type = "why"
    if req.uses_last and len(chords) < 2:
        chords = list(last["progression"])
        if not req.key:
            req.key, req.key_source = last.get("key"), "session"
    req.chords = chords
    return req
