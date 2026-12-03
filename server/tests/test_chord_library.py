"""The 60-chord library (chord_library.py). The chord list questions are in test_chord_list_words.py.

Every shape is checked note by note with music21, every finger number and barre is checked so the diagrams can be
played as drawn, and every note has a guitar sample in public/samples."""

import re
from pathlib import Path

import pytest
from music21 import harmony, pitch

import chord_levels as cl
import chord_library as lib
import export_chord_library

OPEN_STRING_MIDI = (40, 45, 50, 55, 59, 64)  # E2 A2 D3 G3 B3 E4, the same as src/utils/chordAudio.js
SAMPLE_NAMES = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
SAMPLES = Path(__file__).resolve().parents[2] / "public" / "samples" / "acoustic_guitar_steel"
LIBRARY = lib.build_library()


def sounded_midi(frets):
    return [OPEN_STRING_MIDI[s] + f for s, f in enumerate(frets) if f >= 0]


def music21_symbol(chord):
    return harmony.ChordSymbol(re.sub(r"([A-G])b", r"\1-", chord))  # music21 writes a flat as "-"


def test_the_library_has_the_60_chords_of_the_level_tables():
    assert len(LIBRARY) == 60
    counts = {level: len(lib.chords_at_level(level)) for level in (1, 2, 3)}
    assert counts == {1: 8, 2: 24, 3: 28}
    assert lib.chords_at_level(1) == ["C", "D", "E", "G", "A", "Dm", "Em", "Am"]
    for chord, entry in LIBRARY.items():
        assert entry["level"] == cl.chord_level(chord)


@pytest.mark.parametrize("chord", lib.VOCABULARY)
def test_every_shape_plays_exactly_the_notes_of_the_chord(chord):
    frets = LIBRARY[chord]["fingers"]
    played = {pitch.Pitch(midi=m).pitchClass for m in sounded_midi(frets)}
    symbol = music21_symbol(chord)
    wanted = {p.pitchClass for p in symbol.pitches}
    fifth = (symbol.root().pitchClass + 7) % 12
    assert played <= wanted, f"{chord} plays notes that are not in the chord"
    assert wanted - {fifth} <= played, f"{chord} leaves out a note it needs"  # only the fifth may be left out
    lowest = pitch.Pitch(midi=min(sounded_midi(frets))).pitchClass
    assert lowest == symbol.bass().pitchClass, f"{chord} has the wrong lowest note"


@pytest.mark.parametrize("chord", lib.VOCABULARY)
def test_every_fretted_string_has_a_finger_or_a_barre(chord):
    entry = LIBRARY[chord]
    frets, fingers, barres = entry["fingers"], entry["fingerNumbers"], entry["barres"]
    assert len(frets) == len(fingers) == 6
    for s, f in enumerate(frets):
        if f <= 0:
            assert fingers[s] == 0, f"{chord}: string {s} is open or not played but has a finger"
        else:
            assert 1 <= fingers[s] <= 4, f"{chord}: string {s} has no finger number"
    for barre in barres:
        assert barre["finger"] == 1
        for s in range(barre["fromString"], barre["toString"] + 1):
            assert frets[s] >= barre["fret"], f"{chord}: the barre covers a string below its fret"
            if frets[s] == barre["fret"]:
                assert fingers[s] == 1
    # one finger presses one fret, and a higher finger never sits on a lower fret
    used = {}
    for s, f in enumerate(frets):
        if f > 0:
            used.setdefault(fingers[s], set()).add(f)
    assert all(len(f) == 1 for f in used.values()), f"{chord}: a finger is on two frets"
    order = sorted((n, f.pop()) for n, f in used.items())
    assert all(a[1] <= b[1] for a, b in zip(order, order[1:])), f"{chord}: the fingers cross"
    # a finger on more than one string at the same fret must be drawn as a barre (index finger only)
    for s, f in enumerate(frets):
        if f > 0 and fingers[s] == 1 and sum(1 for t, g in enumerate(frets) if g == f and fingers[t] == 1) > 1:
            assert any(b["fromString"] <= s <= b["toString"] and b["fret"] == f for b in barres), chord


def test_f_sharp_minor_is_the_full_barre_with_fingers_1_3_4():
    entry = LIBRARY["F#m"]
    assert entry["fingers"] == [2, 4, 4, 2, 2, 2]
    assert entry["fingerNumbers"] == [1, 3, 4, 1, 1, 1]
    assert entry["barres"] == [{"fret": 2, "fromString": 0, "toString": 5, "finger": 1}]


@pytest.mark.parametrize("chord", lib.VOCABULARY)
def test_every_note_has_a_guitar_sample(chord):
    for midi in sounded_midi(LIBRARY[chord]["fingers"]):
        name = f"{SAMPLE_NAMES[midi % 12]}{midi // 12 - 1}.mp3"
        assert (SAMPLES / name).exists(), f"{chord} needs {name}"


def test_the_web_page_file_matches_the_library():
    """src/data/chordLibrary.json is written by export_chord_library.py. Run it again if this fails."""
    on_disk = export_chord_library.OUT.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert on_disk == export_chord_library.library_json()

