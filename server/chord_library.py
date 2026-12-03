"""The chord library: the 60 chords FretBot teaches, with the shape, finger numbers, barres and level of each one.

This is the one place the chord list comes from:
  - the back end uses it for "Show me all the chords" (tutor.py)
  - the web page's chord library reads src/data/chordLibrary.json, which export_chord_library.py writes from here
    (tests/test_chord_library.py checks that the file still matches)

The 60 chords are the vocabulary of the paper's chord level tables (ChordLogic DataPrePro & Model/tools/chord_levels/
level_rules.py, VOCAB): the 12 roots as major, minor and 7th chords, 8 m7 chords, 8 maj7 chords and 8 slash chords.
The frets come from the guitar dictionary (model_code/guitar_chords.py), the same shapes the guardrail checks, and
the level from chord_levels.py. Only the finger numbers are added here.
"""

import settings  # noqa: F401  (puts model_code/ on the import path first)

import chord_levels as cl
import guitar_chords as gc
import theory_facts as tf

ROOTS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
M7 = ("Am7", "Dm7", "Em7", "Bm7", "Gm7", "Cm7", "F#m7", "C#m7")
MAJ7 = ("Cmaj7", "Dmaj7", "Fmaj7", "Gmaj7", "Amaj7", "Emaj7", "Bbmaj7", "Ebmaj7")
SLASH = ("C/E", "C/G", "D/F#", "G/B", "G/D", "F/C", "Am/C", "Em/B")
VOCABULARY = (ROOTS + tuple(r + "m" for r in ROOTS) + tuple(r + "7" for r in ROOTS) + M7 + MAJ7 + SLASH)

# Finger numbers (1 = index, 2 = middle, 3 = ring, 4 = pinky, 0 = open or not played) for the open and slash shapes,
# from the thickest string to the thinnest. The barre chords get theirs from the shape templates below.
OPEN_FINGERS = {
    "C": (0, 3, 2, 0, 1, 0), "D": (0, 0, 0, 1, 3, 2), "E": (0, 2, 3, 1, 0, 0), "G": (2, 1, 0, 0, 0, 3),
    "A": (0, 0, 1, 2, 3, 0), "F": (0, 0, 3, 2, 1, 1),
    "Am": (0, 0, 2, 3, 1, 0), "Dm": (0, 0, 0, 2, 3, 1), "Em": (0, 2, 3, 0, 0, 0),
    "C7": (0, 3, 2, 4, 1, 0), "D7": (0, 0, 0, 2, 1, 3), "E7": (0, 2, 0, 1, 0, 0), "G7": (3, 2, 0, 0, 0, 1),
    "A7": (0, 0, 2, 0, 3, 0), "B7": (0, 2, 1, 3, 0, 4),
    "Am7": (0, 0, 2, 0, 1, 0), "Dm7": (0, 0, 0, 2, 1, 1), "Em7": (0, 2, 0, 0, 0, 0), "Bm7": (0, 1, 0, 2, 0, 3),
    "Cmaj7": (0, 3, 2, 0, 0, 0), "Dmaj7": (0, 0, 0, 1, 2, 3), "Fmaj7": (0, 0, 3, 2, 1, 0),
    "Gmaj7": (3, 2, 0, 0, 0, 1), "Amaj7": (0, 0, 2, 1, 3, 0), "Emaj7": (0, 3, 1, 2, 0, 0),
    "C/E": (0, 3, 2, 0, 1, 0), "C/G": (4, 3, 2, 0, 1, 0), "D/F#": (1, 0, 0, 2, 4, 3), "G/B": (0, 1, 0, 0, 0, 3),
    "G/D": (0, 0, 0, 0, 0, 3), "F/C": (0, 3, 4, 2, 1, 1), "Am/C": (0, 4, 2, 3, 1, 0), "Em/B": (0, 2, 3, 0, 0, 0),
}
# Open shapes where the index finger lies across the two thinnest strings at fret 1 (a small barre).
SMALL_BARRES = {"F": {"fret": 1, "fromString": 4, "toString": 5, "finger": 1},
                "Dm7": {"fret": 1, "fromString": 4, "toString": 5, "finger": 1},
                "F/C": {"fret": 1, "fromString": 4, "toString": 5, "finger": 1}}
# Barre chords: the index finger lies across the strings at the barre fret.
# E-shape: root on the thickest string, the barre covers all six strings.
E_SHAPE_FINGERS = {"": (1, 3, 4, 2, 1, 1), "m": (1, 3, 4, 1, 1, 1), "7": (1, 3, 1, 2, 1, 1), "m7": (1, 3, 1, 1, 1, 1)}
# A-shape: root on the A string, the thickest string is not played, the barre covers the other five.
A_SHAPE_FINGERS = {"": (0, 1, 2, 3, 4, 1), "m": (0, 1, 3, 4, 2, 1), "7": (0, 1, 3, 1, 4, 1),
                   "m7": (0, 1, 3, 1, 2, 1), "maj7": (0, 1, 3, 2, 4, 1)}

QUALITY_WORDS = {"": ("Major", "major"), "m": ("Minor", "minor"), "7": ("Dominant 7th", "7th"),
                 "m7": ("Minor 7th", "min7"), "maj7": ("Major 7th", "maj7")}


def chord_entry(chord):
    """One chord as the web page's chord library reads it (src/data/chords.js explains the fields)."""
    shape = gc.shape(chord)
    root, q, bass = tf.CHORD_PARTS_RE.match(chord).groups()
    words, category = QUALITY_WORDS[q or ""]
    if chord in OPEN_FINGERS:
        fingers = OPEN_FINGERS[chord]
        barres = [SMALL_BARRES[chord]] if chord in SMALL_BARRES else []
    elif shape["form"] == "E-shape barre":
        fingers = E_SHAPE_FINGERS[q or ""]
        barres = [{"fret": shape["base_fret"], "fromString": 0, "toString": 5, "finger": 1}]
    else:
        fingers = A_SHAPE_FINGERS[q or ""]
        barres = [{"fret": shape["base_fret"], "fromString": 1, "toString": 5, "finger": 1}]
    level = cl.chord_level(chord)
    name = f"{root} {words}" + (f" over {bass}" if bass else "")
    return {"name": name, "fingers": list(shape["frets"]), "fingerNumbers": list(fingers), "barres": barres,
            "difficulty": "beginner" if level < 3 else "intermediate",
            "category": "slash" if bass else category, "level": level}


def build_library():
    """All 60 chords, in the order of VOCABULARY."""
    return {chord: chord_entry(chord) for chord in VOCABULARY}


def chords_at_level(level):
    return [c for c in VOCABULARY if cl.chord_level(c) == level]
