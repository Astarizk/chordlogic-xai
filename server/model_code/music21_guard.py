"""The paper's symbolic validation layer at answer time (Ch. III validation table), with Music21. Added 2026-10-17.

The paper's checks and how they are done here:
  Chord parseability        music21.harmony.ChordSymbol(chord) for every chord             -> check_progression()
  Allowed chord dictionary  the chord must be in guitar_chords.ALLOWED_GUITAR_CHORDS         -> check_progression()
  Key handling              music21.key.Key(user_key)                                       -> m21_key()
  Beginner diatonic profile every chord tone in the key's scale (Music21's pitches); in minor
                            keys V and V7 may use the raised 7th (harmonic minor)          -> check_progression()
  Roman-numeral mapping     music21.roman.romanNumeralFromChord(chord, key) gives the analysis; every numeral the
                            explanation claims ("Dm is ii") is read by music21.roman.RomanNumeral in the key and
                            must have the chord's root and third (spelling-independent: D# and Eb agree)
                                                                                           -> check_explanation()
This is independent of the project's rule engine (theory_facts.py), which wrote the training answers and computes the
facts; app_pipeline.py rejects an answer if either one finds a problem, and reports how often they disagree.
"""

import functools
import re

from music21 import harmony, roman
from music21 import key as m21key

import guitar_chords as gc
import theory_facts as tf


def _flat(note):
    return note[0] + note[1:].replace("b", "-")  # Music21 writes flats as '-' (B- for Bb)


@functools.lru_cache(maxsize=None)  # Music21 objects are read only here; building them is slow
def m21_chord(name):
    """music21.harmony.ChordSymbol of a chord name, or None if it cannot be parsed."""
    m = tf.CHORD_PARTS_RE.match(name or "")
    if not m:
        return None
    root, q, bass = m.groups()
    try:
        cs = harmony.ChordSymbol(_flat(root) + (q or "") + (f"/{_flat(bass)}" if bass else ""))
    except Exception:  # music21 raises several error types for figures it cannot read
        return None
    return cs if cs.pitches else None


@functools.lru_cache(maxsize=None)  # Music21 objects are read only here; building them is slow
def m21_key(key_name):
    tonic, mode = key_name.split()
    return m21key.Key(_flat(tonic).lower() if mode == "minor" else _flat(tonic))


@functools.lru_cache(maxsize=None)  # Music21 objects are read only here; building them is slow
def in_beginner_profile(chord, key_name):
    """Music21's view of the beginner diatonic profile: every chord tone (Music21's pitches) in the key's scale; in
    minor keys a major or dominant-seventh chord a fifth above the tonic may use the raised 7th (harmonic minor).
    The fifth is measured in semitones, so an enharmonic spelling (Gb for F# in B minor) counts the same."""
    cs, kk = m21_chord(chord), m21_key(key_name)
    pcs = {p.pitchClass for p in cs.pitches}
    scale = {p.pitchClass for p in kk.pitches}
    if pcs <= scale:
        return True
    if key_name.endswith("minor"):
        q = tf.CHORD_PARTS_RE.match(chord).group(2) or ""
        fifth_above = (cs.root().pitchClass - kk.tonic.pitchClass) % 12 == 7
        return fifth_above and q in ("", "7") and pcs <= scale | {(kk.tonic.pitchClass + 11) % 12}
    return False


# How a numeral is read in a minor key. The training data and the facts use scale-degree numerals: the letters count
# from the natural minor scale and the case gives the chord's quality (VI = the major chord on the 6th, vi = a minor
# chord there, #vi = a minor chord on the raised 6th). Music21's default (QUALITY) instead lets the case pick the raised
# or natural 6th/7th; Minor67Default.FLAT is Music21's own option for the scale-degree reading. In major keys the two
# readings are the same.
MINOR_67 = roman.Minor67Default.FLAT


@functools.lru_cache(maxsize=None)  # Music21 objects are read only here; building them is slow
def read_numeral(figure, key_name):
    return roman.RomanNumeral(figure, m21_key(key_name), sixthMinor=MINOR_67, seventhMinor=MINOR_67)


def roman_numerals(prog, key_name):
    """The Roman-numeral analysis shown with the answer: the facts' numeral of each chord, checked by Music21
    (numeral_matches); a numeral Music21 does not confirm is replaced by music21.roman.romanNumeralFromChord's figure."""
    kk = m21_key(key_name)
    out = []
    for c in prog:
        num = tf.chord_numeral(c, key_name)
        out.append(num if numeral_matches(c, num, key_name) else roman.romanNumeralFromChord(m21_chord(c), kk).figure)
    return out


def check_progression(prog, key_name):
    """[{check, chord}] for every chord that breaks the paper's progression checks (empty = passes)."""
    problems = []
    for c in dict.fromkeys(prog):
        if m21_chord(c) is None:
            problems.append({"check": "chord_parse", "chord": c})
        elif gc.shape(c) is None:
            problems.append({"check": "allowed_dictionary", "chord": c})
        elif not in_beginner_profile(c, key_name):
            problems.append({"check": "beginner_diatonic", "chord": c})
    return problems


@functools.lru_cache(maxsize=None)  # Music21 objects are read only here; building them is slow
def numeral_matches(chord, claimed, key_name):
    """True if the claimed numeral, read by Music21 in the key, names the chord's root and third."""
    triad = re.sub(r"(maj7|7)$", "", claimed)
    try:
        rn = read_numeral(triad, key_name)
    except Exception:
        return False
    cs = m21_chord(chord)
    root = cs.root().pitchClass
    third = (rn.third.pitchClass - rn.root().pitchClass) % 12
    chord_third = 3 if (tf.CHORD_PARTS_RE.match(chord).group(2) or "") in ("m", "m7") else 4
    return rn.root().pitchClass == root and third == chord_third


def check_explanation(text, key_name):
    """[{check, chord, said, music21}] for every numeral the explanation claims that Music21 does not confirm."""
    problems = []
    for chord, claimed in tf.numeral_claims(text):
        if m21_chord(chord) is None:
            continue
        if not numeral_matches(chord, claimed, key_name):
            problems.append({"check": "roman_numeral", "chord": chord, "said": claimed,
                             "music21": roman.romanNumeralFromChord(m21_chord(chord), m21_key(key_name)).figure})
    return problems
