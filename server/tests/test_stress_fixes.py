"""Rule fixes from the stress test of version 2 on the real model (2026-12-05). The evaluated version is unchanged."""

import pytest

import chord_library
import tutor
from conftest import ask
from intent import read_request

# ---- "What key is X in?" and "Is X a hard chord?" got only the shape -----------------------------------------------


@pytest.mark.parametrize("chord", chord_library.VOCABULARY)
def test_what_key_is_a_chord_in_is_answered_for_all_60(client, chord):
    d = ask(client, f"What key is {chord} in?")
    first = d["text"].split("\n\n")[0]
    assert d["intent"] == "chord_lookup" and d["model"] == "none" and d["displayChord"] == chord
    assert first.startswith("A chord is not in only one key.") and " key" in first


@pytest.mark.parametrize("chord", chord_library.VOCABULARY)
def test_is_a_chord_hard_is_answered_for_all_60(client, chord):
    d = ask(client, f"Is {chord} a hard chord?")
    level = tutor.cl.chord_level(chord)
    assert d["text"].startswith(f"{chord} is ") and f"Level {level}" in d["text"].split("\n\n")[0]


@pytest.mark.parametrize("chord,key,numeral", [("Bm", "B minor", "i"), ("Bm", "G major", "iii"), ("G7", "C major", "V7"),
                                               ("A#", "Bb major", "I"), ("D/F#", "D major", "I")])
def test_the_keys_of_a_chord_come_from_the_theory_code(chord, key, numeral):
    assert (key, numeral) in tutor.keys_of_chord(chord)


def test_a_slash_chord_has_the_keys_of_its_main_chord():
    assert "D/F# is D with F# in the bass" in tutor.chord_key_text("D/F#")


def test_the_evaluated_version_shows_only_the_shape(evaluated):
    assert read_request("What key is Bm in?").chord_ask is None


@pytest.mark.parametrize("message", ["Bm is too hard", "Show me Bm", "How do I play Bm?"])
def test_other_chord_questions_are_not_changed(message):
    assert read_request(message).chord_ask is None


# ---- wrong open or barre claims about named chords ---------------------------------------------------------------

@pytest.mark.parametrize("text,chords", [
    ("Practice tip: start with the open shapes Bb, F and Gm, then work on the barre chords.", {"Bb", "Gm"}),
    ("Next, practice Bm (open) and then D (barre).", {"Bm", "D"})])
def test_a_wrong_shape_claim_about_named_chords_is_rejected(text, chords):
    problems = tutor.live_problems(text, [])
    assert {p["chord"] for p in problems if p["type"] == "guitar_shape"} == chords


@pytest.mark.parametrize("text", ["Start with the open shapes C, G and Am, then work on the barre chord F.",
                                  "Practice start with A (open) and then B and C#m (barre)."])
def test_a_true_shape_claim_passes(text):
    assert not tutor.live_problems(text, [])


# ---- next chord: the learner's spelling, never the last chord again --------------------------------------------------

def test_next_chord_after_sharps_is_read_in_the_sharp_key(client):
    d = ask(client, "What comes after G# C# D#?")
    assert d["key"] == "G# major" and d["progression"][:3] == ["G#", "C#", "D#"]


def test_next_chord_is_not_the_last_chord_under_another_name():
    assert tutor.key_spelling("Eb", "G# major") == "D#"


def test_a_next_chord_that_repeats_the_last_chord_is_replaced(make_client, monkeypatch):
    import engine

    monkeypatch.setattr(engine.MockModel, "next_chord", lambda self, q, context="": "G", raising=False)
    with make_client() as c:
        d = ask(c, "What comes after C G?")
    assert d["progression"][-1] != "G"


def test_more_than_8_chords_says_the_last_8_were_used(client):
    d = ask(client, "What comes after C G Am F C G Am F C?")
    assert "(I used the last 8 chords.)" in d["text"]


# ---- the number of chords asked for ------------------------------------------------------------------------------

@pytest.mark.parametrize("message", ["Give me a 20 chord progression in G", "Give me a 2 chord progression"])
def test_a_length_the_answer_cannot_give_is_said(client, message):
    d = ask(client, message)
    assert "My beginner progressions have 3 to 8 chords" in d["text"]
