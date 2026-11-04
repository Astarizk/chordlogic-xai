"""Music-theory facts and the explanation checker of ChordLogic-XAI, in one self-contained file (data version v3,
2026-10-14). Standard library only, so the same file serves:
  - the preprocessing: the "facts" added to every Stage 2 question (add_facts) - the model learns to explain given
    facts instead of working them out (grounding);
  - the evaluation and the app: the same facts for a new question, and check() for every explanation the model writes.
The copy in MODEL/Training Code must stay identical to this one (tools/rebuild_and_check.py compares them), and
theory_check.py consistency proves that these facts equal the rule engine's (rewrite_rules.role, chord_numeral) for
every key and chord.

    from theory_facts import add_facts, check
    question_input = add_facts("key: G major; progression: G - Cmaj7 - C7 - D")
    errors = check(model_answer, question_input)      # [] = no music-theory error found
"""

# =====================================================================================================
# PLAIN-ENGLISH GUIDE
# -----------------------------------------------------------------------------------------------------
#  role(chord, key)       Roman numeral, job and group (home / away / tension / color / outside) of a chord in a key
#  in_key(chord, key)     True if every note of the chord is in the key's scale (minor: V and V7 may use the raised
#                         seventh of the harmonic minor)
#  add_facts(input)       the question's input + "; facts: ..." (key and chords), "; key chords: ..." (key only) or
#                         "; chord types: ..." (chords without a key)
#  check(text, input)     every music-theory claim in an explanation that contradicts the facts
# =====================================================================================================

import re

FACTS_VERSION = "v3"

# ---- notes and Roman numerals ------------------------------------------------------------------------
PITCH_CLASS = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7,
               "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11}
SHARP_SPELLING = {0: "C", 1: "C#", 2: "D", 3: "D#", 4: "E", 5: "F", 6: "F#", 7: "G", 8: "G#", 9: "A", 10: "A#", 11: "B"}
FLAT_SPELLING = {0: "C", 1: "Db", 2: "D", 3: "Eb", 4: "E", 5: "F", 6: "Gb", 7: "G", 8: "Ab", 9: "A", 10: "Bb", 11: "B"}
FLAT_KEYS = {"major": {"F", "Bb", "Eb", "Ab", "Db", "Gb"}, "minor": {"D", "G", "C", "F", "Bb", "Eb", "Ab"}}
NUMERAL_BY_INTERVAL = {
    "major": {0: "I", 1: "bII", 2: "II", 3: "bIII", 4: "III", 5: "IV", 6: "#IV", 7: "V", 8: "bVI", 9: "VI", 10: "bVII",
              11: "VII"},
    "minor": {0: "I", 1: "bII", 2: "II", 3: "III", 4: "#III", 5: "IV", 6: "#IV", 7: "V", 8: "VI", 9: "#VI", 10: "VII",
              11: "#VII"},
}
CHORD_PARTS_RE = re.compile(r"^([A-G][#b]?)(maj7|m7|m|7)?(?:/([A-G][#b]?))?$")
QUALITY_WORD = {"": "major", "m": "minor", "7": "dominant seventh", "m7": "minor seventh", "maj7": "major seventh"}
INTERVALS = {"": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "m7": (0, 3, 7, 10), "maj7": (0, 4, 7, 11)}


def chord_numeral(chord, key, seventh=True):
    """'Bm7' in 'G major' -> 'iii7' (seventh=False -> 'iii'). Case = quality; root = pitch distance from the tonic."""
    m = CHORD_PARTS_RE.match(chord or "")
    parts = (key or "").split()
    if not m or len(parts) != 2 or parts[0] not in PITCH_CLASS or parts[1] not in NUMERAL_BY_INTERVAL:
        return None
    root, quality = m.group(1), m.group(2) or ""
    num = NUMERAL_BY_INTERVAL[parts[1]][(PITCH_CLASS[root] - PITCH_CLASS[parts[0]]) % 12]
    if quality in ("m", "m7"):
        num = num.lower()
    if seventh:
        num += {"maj7": "maj7", "m7": "7", "7": "7"}.get(quality, "")
    return num


# ---- the job of a chord in a key (the rule engine's table, with the 2026-10-14 theory corrections) ---------
FUNCTIONS = {
    ("major", 0, "dom"): "the home chord with an added flat seventh, it leads toward IV",
    ("major", 0, "maj"): "the tonic, the home chord where the music feels at rest",
    ("major", 0, "min"): "outside the key, the minor version of the home chord",
    ("major", 2, "dom"): "outside the key, a secondary dominant (V of V) that leads to V",
    ("major", 2, "maj"): "outside the key, a secondary dominant (V of V) that leads to V",
    ("major", 2, "min"): "a pre-dominant chord that often leads to V",
    ("major", 3, "maj"): "outside the key, borrowed from the parallel minor",
    ("major", 4, "dom"): "outside the key, a secondary dominant (V of vi) that leads to vi",
    ("major", 4, "maj"): "outside the key, a secondary dominant (V of vi) that leads to vi",
    ("major", 4, "min"): "a minor chord that shares two notes with the home chord",
    ("major", 5, "maj"): "the subdominant, it moves the music away from home",
    ("major", 5, "min"): "outside the key, the minor iv borrowed from the parallel minor (a bittersweet color)",
    ("major", 7, "dom"): "the dominant seventh, strong tension that pulls back to I",
    ("major", 7, "maj"): "the dominant, it builds tension that pulls back to I",
    ("major", 8, "maj"): "outside the key, borrowed from the parallel minor (a dramatic lift)",
    ("major", 9, "dom"): "outside the key, a secondary dominant (V of ii) that leads to ii",
    ("major", 9, "maj"): "outside the key, a secondary dominant (V of ii) that leads to ii",
    ("major", 9, "min"): "the relative minor, a softer and sadder partner of the home chord",
    ("major", 10, "maj"): "outside the key, borrowed from the parallel minor (a common rock sound)",
    ("minor", 0, "dom"): "outside the key, the major home chord with a flat seventh, it leads toward iv",
    ("minor", 0, "maj"): "outside the key, the major version of the home chord (a bright, hopeful resolution)",
    ("minor", 0, "min"): "the tonic, the home chord where the music feels at rest",
    ("minor", 3, "maj"): "the relative major, a brighter chord built on the third note of the scale",
    ("minor", 5, "dom"): "outside the natural minor key, a major IV (a brighter, Dorian color)",
    ("minor", 5, "maj"): "outside the natural minor key, a major IV (a brighter, Dorian color)",
    ("minor", 5, "min"): "the subdominant, it moves the music away from home",
    ("minor", 7, "dom"): "the dominant seventh (from the harmonic minor scale), strong tension that resolves to i",
    ("minor", 7, "maj"): "the dominant (from the harmonic minor scale), it pulls strongly back to i",
    ("minor", 7, "min"): "the minor dominant, a gentle pull back to i",
    ("minor", 8, "maj"): "the submediant, a warm major chord",
    ("minor", 10, "dom"): "the subtonic seventh, it leads to III",
    ("minor", 10, "maj"): "the subtonic, a major chord a whole step below the home chord that often leads to i or III",
}
EXTRA_FUNCTIONS = {
    ("minor", 2, "maj"): "outside the key, a secondary dominant (V of V) that leads to V",
    ("minor", 2, "dom"): "outside the key, a secondary dominant (V of V) that leads to V",
    ("minor", 3, "dom"): "outside the key, a secondary dominant (V of VI) that leads to VI",
}
GENERIC_JOB = "outside the key, a chromatic chord that adds color"
IVMAJ7_JOB = ("the subdominant with an added major seventh, which moves the music away from home with a soft, "
              "dreamy sound")
I7_JOB = ("outside the key, the home chord with an added flat seventh, a secondary dominant (V of IV) that leads "
          "to IV")
OPEN_SHAPES = {"A", "A7", "Am", "Am7", "Amaj7", "B7", "Bm7", "C", "C7", "Cmaj7", "D", "D7", "Dm", "Dm7", "Dmaj7", "E",
               "E7", "Em", "Em7", "Emaj7", "Fmaj7", "G", "G7", "Gmaj7"}


def role(chord, key):
    """(numeral, family, job, group, bass) of a chord in a key. group: home / away / tension / color / outside."""
    root, q, bass = CHORD_PARTS_RE.match(chord).groups()
    q = q or ""
    tonic, mode = key.split()
    interval = (PITCH_CLASS[root] - PITCH_CLASS[tonic]) % 12
    family = {"": "maj", "maj7": "maj", "m": "min", "m7": "min", "7": "dom"}[q]
    job = FUNCTIONS.get((mode, interval, family)) or EXTRA_FUNCTIONS.get((mode, interval, family), GENERIC_JOB)
    if q == "maj7" and job.startswith(("the dominant", "the minor dominant")):
        job = GENERIC_JOB
    if q == "maj7" and (mode, interval) == ("major", 5):
        job = IVMAJ7_JOB
    if q == "maj7" and (mode, interval) == ("minor", 10):
        job = GENERIC_JOB
    if q == "7" and (mode, interval) == ("major", 0):
        job = I7_JOB
    if job.startswith("outside"):
        group = "outside"
    elif interval == 0:
        group = "home"
    elif job.startswith(("the dominant", "the minor dominant")):
        group = "tension"
    elif job.startswith(("the subdominant", "a pre-dominant")):
        group = "away"
    else:
        group = "color"
    return chord_numeral(chord, key), family, job, group, bass


def strip_outside(job):
    return job.replace("outside the key, ", "").replace("outside the natural minor key, ", "")


def short_job(job):
    return job.split(",")[0].split(" (")[0]


def on_home_note(chord, key):
    return PITCH_CLASS[CHORD_PARTS_RE.match(chord).group(1)] == PITCH_CLASS[key.split()[0]]


def chord_pcs(chord):
    root, q, bass = CHORD_PARTS_RE.match(chord).groups()
    pcs = {(PITCH_CLASS[root] + i) % 12 for i in INTERVALS[q or ""]}
    if bass:
        pcs.add(PITCH_CLASS[bass])
    return pcs


def key_pcs(key):
    tonic, mode = key.split()
    steps = (0, 2, 4, 5, 7, 9, 11) if mode == "major" else (0, 2, 3, 5, 7, 8, 10)
    return {(PITCH_CLASS[tonic] + s) % 12 for s in steps}


def in_key(chord, key):
    """Every chord tone in the key's scale. Minor keys: V and V7 may also use the raised seventh (harmonic minor)."""
    pcs = chord_pcs(chord)
    if pcs <= key_pcs(key):
        return True
    tonic, mode = key.split()
    root, q, _ = CHORD_PARTS_RE.match(chord).groups()
    if mode == "minor" and (PITCH_CLASS[root] - PITCH_CLASS[tonic]) % 12 == 7 and (q or "") in ("", "7"):
        return pcs <= key_pcs(key) | {(PITCH_CLASS[tonic] + 11) % 12}
    return False


# ---- the facts added to a question ---------------------------------------------------------------------
GROUP_WORDS = {"home": "home", "away": "moves away from home", "tension": "tension", "color": "color"}
# the key's own chords (interval from the tonic, quality); the minor list includes the harmonic-minor V and V7
KEY_CHORDS = {"major": [(0, ""), (2, "m"), (4, "m"), (5, ""), (7, ""), (9, "m")],
              "minor": [(0, "m"), (3, ""), (5, "m"), (7, "m"), (7, ""), (8, ""), (10, "")]}
KEY_SEVENTHS = {"major": [(0, "maj7"), (2, "m7"), (4, "m7"), (5, "maj7"), (7, "7"), (9, "m7")],
                "minor": [(0, "m7"), (3, "maj7"), (5, "m7"), (7, "m7"), (7, "7"), (8, "maj7"), (10, "7")]}
KEY_RE = re.compile(r"key:\s*([A-G][#b]? (?:major|minor))")


def chord_fact(chord, key):
    num, _, job, group, bass = role(chord, key)
    num = num + (f" with {bass} in the bass" if bass else "")
    if group == "outside":
        return f"{chord} = {num}, outside the key: {strip_outside(job)}"
    return f"{chord} = {num}, in the key, {GROUP_WORDS[group]}: {job}"


def shapes(chords):
    plain = [c for c in dict.fromkeys(chords) if "/" not in c]
    opens = [c for c in plain if c in OPEN_SHAPES]
    barres = [c for c in plain if c not in OPEN_SHAPES]
    return f"open shapes: {', '.join(opens) or 'none'} | barre chords: {', '.join(barres) or 'none'}"


def key_chord_names(key, table):
    tonic, mode = key.split()
    spell = FLAT_SPELLING if (tonic in FLAT_KEYS[mode] or "b" in tonic) else SHARP_SPELLING
    return [spell[(PITCH_CLASS[tonic] + iv) % 12] + q for iv, q in table[mode]]


def key_facts_text(key):
    triads = key_chord_names(key, KEY_CHORDS)
    sevenths = key_chord_names(key, KEY_SEVENTHS)
    fmt = lambda cs: ", ".join(f"{chord_numeral(c, key)} = {c}" for c in cs)  # noqa: E731
    return f"{fmt(triads)} | with sevenths: {fmt(sevenths)} | {shapes(triads + sevenths)}"


def chord_types_text(chords):
    distinct = [c for c in dict.fromkeys(chords) if CHORD_PARTS_RE.match(c)]
    return ", ".join(f"{c} = {QUALITY_WORD[CHORD_PARTS_RE.match(c).group(2) or '']}" for c in distinct)


def extract_progression_chords(input_text):
    m = re.search(r"progression:\s*(.+?)(?:;|$)", input_text)
    if not m:
        return []
    return [c.strip() for c in m.group(1).split(" - ") if c.strip()]


def add_facts(input_text):
    """The question input with its facts: "; facts: ..." (key + chords), "; key chords: ..." (key only),
    "; chord types: ..." (chords, no key). Unchanged if it already has facts or has neither key nor chords."""
    if re.search(r"; (?:facts|key chords|chord types): ", input_text):
        return input_text
    km = KEY_RE.search(input_text)
    prog = [c for c in extract_progression_chords(input_text) if CHORD_PARTS_RE.match(c)]
    if km and prog:
        key = km.group(1)
        facts = " | ".join(chord_fact(c, key) for c in dict.fromkeys(prog))
        return f"{input_text}; facts: {facts} | {shapes(prog)}"
    if km:
        return f"{input_text}; key chords: {key_facts_text(km.group(1))}"
    if prog:
        return f"{input_text}; chord types: {chord_types_text(prog)}"
    return input_text


# ---- the checker ---------------------------------------------------------------------------------------
CHORD = r"[A-G][#b]?(?:maj7|m7|m|7)?(?:/[A-G][#b]?)?"
CHORD_RE = re.compile(rf"(?<![A-Za-z0-9#/]){CHORD}(?![A-Za-z0-9#/])")
LIST_AT_START_RE = re.compile(rf"^(?:Next, |Then |Also, )?((?:{CHORD}, )*{CHORD}(?: and {CHORD})?) ")
# a chord-shaped word in prose; extended spellings are captured whole so "D6" is one (foreign) chord
CHORD_IN_PROSE_RE = re.compile(
    r"(?<![A-Za-z0-9#/])[A-G](?:#|b)?"
    r"(?:maj7|maj9|maj|m7b5|m7|m9|m6|m|dim7|dim|aug|sus2|sus4|sus|add9|add2|5|6|7|9|11|13)?"
    r"(?:/[A-G](?:#|b)?)?(?![A-Za-z0-9#])")
_RN = r"(?:b|#)?(?:VII|VI|IV|V|III|II|I|vii|vi|iv|v|iii|ii|i)(?:maj7|7)?"
_CH = r"[A-G](?:#|b)?(?:maj7|m7|m|7)?(?:/[A-G](?:#|b)?)?"
_NB = r"(?![A-Za-z0-9#/])"
NUMERAL_CLAIM_RES = (
    (re.compile(rf"(?<![A-Za-z0-9#/])({_CH}) (?:is|as|acts as|serves as|becomes) (?:the |a |an )?"
                rf"(?:[a-z-]+ )?({_RN}){_NB}"), "ch_rn"),
    (re.compile(rf"(?<![A-Za-z0-9#/])({_CH}) \(({_RN})\)"), "ch_rn"),
    (re.compile(rf"(?<![A-Za-z0-9#])({_RN}) (?:is|=) (?:the |a |an )?({_CH}){_NB}"), "rn_ch"),
    (re.compile(rf"(?<![A-Za-z0-9#])({_RN}) chord,? (?:the |which is )?({_CH}){_NB}(?!,? which)"), "rn_ch"),
    (re.compile(rf"(?<![A-Za-z0-9#])({_RN}) \(({_CH})\)"), "rn_ch"),
    (re.compile(rf"(?<![A-Za-z0-9#])({_RN}) (?:means|refers to|stands for) (?:the |a |an )?({_CH}){_NB}"), "rn_ch"),
)
_WORD_CHORD_RE = re.compile(r"(?<![A-Za-z0-9#/])([A-G][#b]?) (minor|major)\b", re.I)
_SPELLED_ACCIDENTAL_RE = re.compile(r"\b(sharp|flat) (?=(?:VII|VI|IV|V|III|II|I|vii|vi|iv|v|iii|ii|i)\b)", re.I)


def numeral_claims(text):
    """[(chord, claimed numeral)] for every chord-numeral statement in the text."""
    text = _SPELLED_ACCIDENTAL_RE.sub(lambda m: "#" if m.group(1).lower() == "sharp" else "b", text)
    text = _WORD_CHORD_RE.sub(lambda m: m.group(1) + ("m" if m.group(2).lower() == "minor" else ""), text)
    found = []
    for rx, order in NUMERAL_CLAIM_RES:
        for m in rx.finditer(text):
            found.append((m.group(1), m.group(2)) if order == "ch_rn" else (m.group(2), m.group(1)))
    return found


def allowed_chord_names(input_text):
    """Chord names an explanation may use: the progression's chords, their roots, the key's tonic and tonic chord,
    and "A" (the article)."""
    prog = extract_progression_chords(input_text)
    allowed = set(prog) | {"A"}
    allowed |= {re.match(r"[A-G][#b]?", c).group(0) for c in prog if re.match(r"[A-G][#b]?", c)}
    km = re.search(r"key:\s*([A-G][#b]?) (major|minor)", input_text)
    if km:
        allowed |= {km.group(1), km.group(1) + ("m" if km.group(2) == "minor" else "")}
    return allowed


CATEGORY_RULES = [  # the first match wins ("a softer partner of the home chord" is the relative minor, not home)
    ("outside", r"outside the (?:natural minor )?key|do(?:es)? not belong|borrowed|chromatic|secondary dominant"),
    ("relative minor", r"relative minor"),
    ("relative major", r"relative major"),
    ("submediant", r"submediant"),
    ("subtonic", r"subtonic"),
    ("mediant", r"shares two notes with the home chord"),
    ("tension", r"(?<!pre-)\bdominant\b|builds? tension|tension that|creates? a pull|pulls? (?:strongly )?back|"
                r"wants? to resolve|lean forward|expect a return home|wants to move back home|creates? the tension"),
    ("away", r"subdominant|pre-dominant|moves? (?:the music )?away from home|away from home|leaves home|trip away|"
             r"moving forward|carry the progression away|away from its starting point|away from the home chord"),
    ("home", r"\btonic\b|home chord|rests? at home|is home|home base|feels like home|center of the key|at rest|"
             r"comes to rest|feels? settled|end of a sentence|built on the home note|flavors of the home chord"),
]
CATEGORY_RES = [(name, re.compile(rx, re.I)) for name, rx in CATEGORY_RULES]
REST_RE = re.compile(r"rests? at home|at rest|settled|end of a sentence|comes to rest|\btonic\b|home base|"
                     r"center of the key|feels like home|is home\b", re.I)
NARRATIVE_RE = re.compile(r"\b(?:starts from|goes to|moves to|move to|keeps coming back|keep returning|comes? back to|"
                          r"ends on|passes through|leads to|lead to|lands?\b|\bresolves\b|After |hands over|moves on to|"
                          r"pulls strongly toward|releases|Right after|never lands|Step 4|So:)", re.I)
KEY_NAME_RE = re.compile(r"[A-G][#b]? (?:major|minor)\b")
SAID_IN_RE = re.compile(r"(?<!not )belongs? to the key|from inside the key|chords from the key|colors from the key")
OPEN_RE = re.compile(r"(?:uses? (?:an )?open shapes?|(?:is|are) (?:an |all )?(?:easy )?open (?:chords?|shapes?))")
BARRE_RE = re.compile(r"(?:(?:is|are) usually (?:a |played as (?:a )?)?barre chords?|needs? a barre)")
ALL_OPEN_RE = re.compile(r"Every chord here is an open shape|all of these are open chords|No barre chords are needed")


def category(text):
    for name, rx in CATEGORY_RES:
        if rx.search(text):
            return name
    return None


def chord_category(chord, key):
    _, _, job, group, _ = role(chord, key)
    return "outside" if group == "outside" else (category(job) or group)


def job_variants(job):
    stripped = strip_outside(job)
    return {job, stripped, short_job(stripped), stripped.split(",")[0]}


def clauses(text):
    return [c.strip() for c in re.split(r"(?<=[.;])\s+", text) if c.strip()]


def check(text, input_text):
    """[{type, chord, said, truth, clause}] for every claim in the explanation that contradicts the facts.
    Types: numeral, invented_chord, membership, function, guitar_shape. The input may carry facts (add_facts)."""
    km = KEY_RE.search(input_text)
    if not km:
        return []
    key = km.group(1)
    prog = list(dict.fromkeys(c for c in extract_progression_chords(input_text) if CHORD_PARTS_RE.match(c)))
    errors = []

    def err(kind, chord, said, truth, clause):
        errors.append({"type": kind, "chord": chord, "said": said, "truth": truth, "clause": clause})

    for ch, rn in numeral_claims(text):
        if not CHORD_PARTS_RE.match(ch):
            continue
        correct = chord_numeral(ch, key)
        if correct and re.sub(r"(maj7|7)$", "", rn) != re.sub(r"(maj7|7)$", "", correct):
            err("numeral", ch, rn, correct, "")
    if prog:
        for ch in sorted(set(CHORD_IN_PROSE_RE.findall(text)) - allowed_chord_names(input_text)):
            err("invented_chord", ch, "named", "not in the progression", "")

    for clause in clauses(text):
        bare = KEY_NAME_RE.sub("<key>", clause)  # "F# minor" names the key, not the chord F#
        named = [c for c in dict.fromkeys(CHORD_RE.findall(bare)) if c in prog]
        if not named:
            continue
        m = LIST_AT_START_RE.match(bare)
        subject = [c for c in re.findall(CHORD, m.group(1))] if m else None
        subject = subject if subject and all(c in prog for c in subject) else None
        targets = subject if subject else (named if len(named) == 1 else None)
        if ALL_OPEN_RE.search(clause):
            for c in prog:
                if "/" not in c and c not in OPEN_SHAPES:
                    err("guitar_shape", c, "open", "barre", clause)
        for part in re.split(r" and (?=[A-G])|, while |; | then work on ", clause):
            cs = [c for c in CHORD_RE.findall(part) if c in prog and "/" not in c]
            if OPEN_RE.search(part):
                for c in cs:
                    if c not in OPEN_SHAPES:
                        err("guitar_shape", c, "open", "barre", clause)
            elif BARRE_RE.search(part) or part.startswith("barre chord"):
                for c in cs:
                    if c in OPEN_SHAPES:
                        err("guitar_shape", c, "barre", "open", clause)
        if targets is None:
            continue
        said_in = SAID_IN_RE.search(clause)
        said_out = CATEGORY_RES[0][1].search(clause)
        for c in targets:
            truth = in_key(c, key)
            if said_out and truth:
                err("membership", c, "outside the key", "in the key", clause)
            elif said_in and not truth:
                err("membership", c, "in the key", "outside the key", clause)
        if said_out or said_in or re.search(r"open shape|barre|Step 2|Roman numeral|numerals", clause) \
                or NARRATIVE_RE.search(clause):
            continue
        claimed = category(bare)
        if claimed in (None, "outside"):
            continue
        for c in targets:
            truth = chord_category(c, key)
            if truth == claimed or any(v and v in clause for v in job_variants(role(c, key)[2])):
                continue
            if claimed == "home" and on_home_note(c, key) and not REST_RE.search(clause):
                continue  # "the home chord with an added flat seventh" describes I7 correctly
            err("function", c, claimed, truth, clause)
    return errors
