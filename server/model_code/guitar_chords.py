"""The allowed guitar chord dictionary with fretboard coordinates (paper, Ch. III validation table: "Chord name must
exist in ALLOWED_GUITAR_CHORDS with fretboard coordinates"). Added 2026-10-17. Standard tuning E-A-D-G-B-E.

    from guitar_chords import ALLOWED_GUITAR_CHORDS, shape
    shape("F")   -> {"frets": [-1, -1, 3, 2, 1, 1], "base_fret": 1, "type": "barre", "form": "small barre (beginner F)"}

Each entry: frets for the strings low E, A, D, G, B, high E (-1 = not played, 0 = open string), the lowest fretted
position (base_fret), and the type: "open" (first position, the open shapes of theory_facts.OPEN_SHAPES) or "barre"
(E-shape with the root on the low E string, or A-shape with the root on the A string, whichever sits lower on the
neck). The scope is the project's beginner vocabulary: the 12 roots x major, minor, 7, m7, maj7 (both spellings of
each black key), and the vocabulary's 8 curated slash chords (D/F#, C/G, G/B, C/E, F/C, Em/B, Am/C, G/D; Stage 1
preprocessing). Other chords are not in the dictionary, so a beginner answer that uses them is rejected (paper:
"Reject unsupported chord shapes").
check_shapes() proves every shape: the notes it sounds are exactly the chord's notes (the fifth may be left out) and
its lowest note is the root (for a slash chord: the bass).
"""

import theory_facts as tf

TUNING = (4, 9, 2, 7, 11, 4)  # pitch classes of the open strings E A D G B E
ROOTS = ("C", "C#", "Db", "D", "D#", "Eb", "E", "F", "F#", "Gb", "G", "G#", "Ab", "A", "A#", "Bb", "B")
QUALITIES = ("", "m", "7", "m7", "maj7")

# first-position shapes (low E -> high E); the same set as theory_facts.OPEN_SHAPES
OPEN = {
    "A": "x02220", "A7": "x02020", "Am": "x02210", "Am7": "x02010", "Amaj7": "x02120",
    "B7": "x21202", "Bm7": "x20202",
    "C": "x32010", "C7": "x32310", "Cmaj7": "x32000",
    "D": "xx0232", "D7": "xx0212", "Dm": "xx0231", "Dm7": "xx0211", "Dmaj7": "xx0222",
    "E": "022100", "E7": "020100", "Em": "022000", "Em7": "020000", "Emaj7": "021100",
    "Fmaj7": "xx3210",
    "G": "320003", "G7": "320001", "Gmaj7": "320002",
}
# the beginner vocabulary's curated slash chords (first position; F/C keeps the small F barre on the top strings)
SLASH = {"C/G": ("332010", "open"), "C/E": ("032010", "open"), "D/F#": ("200232", "open"), "G/B": ("x20003", "open"),
         "G/D": ("xx0003", "open"), "Em/B": ("x22000", "open"), "Am/C": ("x32210", "open"), "F/C": ("x33211", "barre")}
# F comes first as a small barre on the top two strings, because beginners learn it before the full barre shape.
# It is still one chord name, so the dictionary keeps its 93 names and its 31 open and 62 barre shapes.
EASIER = {"F": ("xx3211", "small barre (beginner F)")}
FULL_SHAPES = {"F": {"frets": [1, 3, 3, 2, 1, 1], "base_fret": 1, "type": "barre", "form": "E-shape barre"}}
# movable barre shapes as offsets from the barre fret (None = string not played)
E_SHAPE = {"": (0, 2, 2, 1, 0, 0), "m": (0, 2, 2, 0, 0, 0), "7": (0, 2, 0, 1, 0, 0), "m7": (0, 2, 0, 0, 0, 0),
           "maj7": (0, None, 1, 1, 0, None)}
A_SHAPE = {"": (None, 0, 2, 2, 2, 0), "m": (None, 0, 2, 2, 1, 0), "7": (None, 0, 2, 0, 2, 0),
           "m7": (None, 0, 2, 0, 1, 0), "maj7": (None, 0, 2, 1, 2, 0)}


def _from_text(text):
    return [-1 if ch == "x" else int(ch) for ch in text]


def _barre(root, q):
    best = None
    for form, table, string in (("E-shape barre", E_SHAPE, 0), ("A-shape barre", A_SHAPE, 1)):
        fret = (tf.PITCH_CLASS[root] - TUNING[string]) % 12
        if fret == 0:
            fret = 12  # an open-string root: the barre version sits at the 12th fret (only used if no open shape)
        frets = [-1 if off is None else fret + off for off in table[q]]
        if best is None or fret < best["base_fret"]:
            best = {"frets": frets, "base_fret": fret, "type": "barre", "form": form}
    return best


def _build():
    chords = {}
    for root in ROOTS:
        for q in QUALITIES:
            name = root + q
            if name in OPEN:
                frets = _from_text(OPEN[name])
                played = [f for f in frets if f > 0]
                chords[name] = {"frets": frets, "base_fret": min(played) if played else 0, "type": "open",
                                "form": "open (first position)"}
            elif name in EASIER:
                frets = _from_text(EASIER[name][0])
                chords[name] = {"frets": frets, "base_fret": min(f for f in frets if f > 0), "type": "barre",
                                "form": EASIER[name][1]}
            else:
                chords[name] = _barre(root, q)
    for name, (text, kind) in SLASH.items():
        frets = _from_text(text)
        chords[name] = {"frets": frets, "base_fret": min([f for f in frets if f > 0] or [0]), "type": kind,
                        "form": "slash chord (first position)"}
    return chords


ALLOWED_GUITAR_CHORDS = _build()


def shape(chord):
    """The dictionary entry of a chord, or None if it is not an allowed beginner chord."""
    return ALLOWED_GUITAR_CHORDS.get(chord)


def sounded_pcs(frets):
    return [(TUNING[s] + f) % 12 for s, f in enumerate(frets) if f >= 0]


def check_shapes():
    """[(chord, problem)] for every shape whose notes are not the chord's notes (empty = all correct)."""
    problems = []
    for name, entry in ALLOWED_GUITAR_CHORDS.items():
        notes = sounded_pcs(entry["frets"])
        want = tf.chord_pcs(name)
        root_name, _, bass = tf.CHORD_PARTS_RE.match(name).groups()
        root = tf.PITCH_CLASS[root_name]
        low = tf.PITCH_CLASS[bass] if bass else root  # the lowest note: the bass of a slash chord, else the root
        fifth = (root + 7) % 12
        if not set(notes) <= want or not (want - {fifth}) <= set(notes):
            problems.append((name, f"sounds {sorted(set(notes))}, chord has {sorted(want)}"))
        elif notes[0] != low:
            problems.append((name, "the lowest note is not the root (or the bass)"))
        if "/" not in name and (entry["type"] == "open") != (name in tf.OPEN_SHAPES):
            problems.append((name, "open/barre label differs from theory_facts.OPEN_SHAPES"))
    return problems


if __name__ == "__main__":
    bad = check_shapes()
    print(f"{len(ALLOWED_GUITAR_CHORDS)} chords | open {sum(e['type'] == 'open' for e in ALLOWED_GUITAR_CHORDS.values())} "
          f"| barre {sum(e['type'] == 'barre' for e in ALLOWED_GUITAR_CHORDS.values())} | problems: {bad or 'none'}")
