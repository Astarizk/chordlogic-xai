"""Chord levels (chord_levels.py): every dictionary chord has a level, the levels follow the open/barre shapes of the
dictionary, and every answer carries them. In mock mode, like every other test."""

import pytest

import chord_levels as cl
import guitar_chords as gc
import theory_facts as tf
from conftest import ask


def test_every_dictionary_chord_has_a_level():
    levels = {c: cl.chord_level(c) for c in gc.ALLOWED_GUITAR_CHORDS}
    assert set(levels.values()) == {1, 2, 3}
    assert sorted(c for c, lv in levels.items() if lv == 1) == sorted(cl.LEVEL_1)
    # 8 first chords, 24 other open chords (with the small F), 61 barre chords: the 93 names of the dictionary
    assert [sum(lv == x for lv in levels.values()) for x in (1, 2, 3)] == [8, 24, 61]


def test_the_levels_follow_the_open_and_barre_shapes():
    for chord in gc.ALLOWED_GUITAR_CHORDS:
        level, kind = cl.chord_level(chord), gc.shape(chord)["type"]
        if chord in cl.SMALL_BARRE_LEVEL_2:
            assert (level, kind) == (2, "barre")
        elif kind == "open":
            assert level in (1, 2)
        else:
            assert level == 3, chord
    # the same open shapes as the checker behind the paper's results
    assert {c for c in gc.ALLOWED_GUITAR_CHORDS if "/" not in c and cl.chord_level(c) in (1, 2)} - {"F"} == \
        tf.OPEN_SHAPES


@pytest.mark.parametrize("chord, level", [("C", 1), ("Em", 1), ("G7", 2), ("Am7", 2), ("D/F#", 2), ("F", 2),
                                          ("Bm", 3), ("F#m", 3), ("Bb", 3), ("F/C", 3), ("Cadd9", None),
                                          ("Dsus4", None), ("G5", None)])
def test_single_chords(chord, level):
    assert cl.chord_level(chord) == level
    info = cl.level_info(chord)
    assert (info is None) if level is None else (info["level"], info["label"]) == (level, cl.LABELS[level])


def test_the_hardest_chord_sets_the_level_of_a_progression():
    easy = cl.progression_level(["G", "D", "Em", "C"])
    assert (easy["level"], easy["label"], easy["hardest"]) == (1, "Beginner", ["G", "D", "Em", "C"])
    hard = cl.progression_level(["G", "D", "Bm", "C", "G"])
    assert (hard["level"], hard["label"], hard["hardest"]) == (3, "Early-intermediate", ["Bm"])
    assert hard["by_level"] == {"1": ["G", "D", "C"], "2": [], "3": ["Bm"]}
    assert cl.progression_level([]) is None and cl.progression_level(["Cadd9"]) is None


def test_a_progression_answer_carries_the_levels(client):
    d = ask(client, "Give me a progression in G major")
    level = d["chord_level"]
    assert set(level["chords"]) == set(d["progression"])
    assert level["level"] == max(cl.chord_level(c) for c in d["progression"])
    assert d["difficulty"] == "beginner"  # the paper's field stays as it was
    for chord, shape in d["chord_shapes"].items():
        assert shape["level"] == cl.chord_level(chord) and shape["level_label"] == cl.LABELS[shape["level"]]


@pytest.mark.parametrize("prompt, chord, level", [("Show me a C chord", "C", 1), ("can you show me a F chord?", "F", 2),
                                                  ("Show me Bm", "Bm", 3)])
def test_a_lookup_shows_the_chord_level(client, prompt, chord, level):
    d = ask(client, prompt)
    assert d["displayChord"] == chord and d["chord_shapes"][chord]["level"] == level
    assert d["chord_level"]["level"] == level


def test_an_answer_without_chords_has_no_level(client):
    assert ask(client, "hi")["chord_level"] is None
    assert ask(client, "How do I play Cadd9?")["chord_level"] is None
