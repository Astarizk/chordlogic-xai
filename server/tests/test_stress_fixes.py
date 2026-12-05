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


# ---- part 2: numerals, positions in the last progression, typos, capitals, Taglish ------------------------------------

@pytest.mark.parametrize("message,chord", [("What is the V of Eb?", "Bb"), ("Which chord is the IV of F#?", "B"),
                                           ("What is the bVII in D?", "C"), ("What is the ii chord in A major?", "Bm"),
                                           ("what is chord number 5 in G", "D"), ("What is the V of A minor?", "E")])
def test_a_numeral_of_a_key_is_answered_from_the_theory_code(client, message, chord):
    d = ask(client, message)
    assert d["model"] == "none" and d["displayChord"] == chord, (message, d["text"])
    assert f"chord is {chord}" in d["text"]


def test_a_wrong_numeral_claim_is_corrected(client):
    d = ask(client, "Explain why Bm is the V of G")
    assert "Not quite: Bm is not the V of G major. In G major, Bm is the iii chord." in d["text"]
    assert d["displayChord"] == "D"


@pytest.mark.parametrize("message", ["What is the vii in C?", "what is chord number 7 in C"])
def test_the_diminished_step_is_named_and_not_taught(client, message):
    d = ask(client, message)
    assert "Bdim (B diminished)" in d["text"] and "Bm" not in d["text"]


@pytest.mark.parametrize("message,chords", [("Explain I V vi IV in E", ["E", "B", "C#m", "A"]),
                                            ("Explain ii V I in Bb", ["Cm", "F", "Bb"])])
def test_numerals_with_spaces_are_read_as_a_progression(message, chords):
    req = read_request(message)
    assert req.intent == "progression_explanation" and req.chords == chords


def test_the_job_of_a_numeral_keeps_its_route():
    assert read_request("What is the job of the V chord in G major?").intent == "progression_explanation"


LAST_G = {"kind": "progression", "key": "G major", "progression": ["G", "D", "C", "G"]}


@pytest.mark.parametrize("message,chord", [("what is the second chord?", "D"), ("what is the last one?", "G"),
                                           ("how do I play the first chord?", "G"), ("the third one", "C")])
def test_a_chord_of_the_last_progression_by_its_place(message, chord):
    req = read_request(message, LAST_G)
    assert req.intent == "chord_lookup" and req.chords == [chord]


def test_the_place_of_a_chord_is_said(client):
    first = ask(client, "Give me a progression in G major")
    d = ask(client, "what is the second chord?", first["session_id"])
    second = first["progression"][1]
    assert d["displayChord"] == second and d["text"].startswith(f"The second chord is {second}")


def test_change_the_third_chord_keeps_the_job():
    req = read_request("change the third chord", LAST_G)
    assert req.intent == "progression_explanation" and req.chords[2] != "C" and req.chords[:2] == ["G", "D"]
    assert tutor.tf.role(req.chords[2], "G major")[3] == tutor.tf.role("C", "G major")[3]


def test_show_me_how_to_play_it_after_a_progression():
    req = read_request("show me how to play it", LAST_G)
    assert req.intent == "chord_lookup" and req.chords == ["G"]


def test_a_place_past_the_end_says_so(client):
    first = ask(client, "Give me a progression in G major")
    d = ask(client, "what is the eighth chord?", first["session_id"])
    if len(first["progression"]) < 8:
        assert "has only" in d["text"]


@pytest.mark.parametrize("message,intent,chords", [("show me a g chrod", "chord_lookup", ["G"]),
                                                   ("SHOW ME A C CHORD", "chord_lookup", ["C"]),
                                                   ("EXPLAIN G D EM C", "progression_explanation", ["G", "D", "Em", "C"])])
def test_typos_and_capitals_are_read(message, intent, chords):
    req = read_request(message)
    assert req.intent == intent and req.chords == chords


def test_all_capitals_keep_the_key():
    req = read_request("GIVE ME A PROGRESSION IN E MINOR")
    assert req.intent == "progression_generation" and req.key == "E minor"


def test_sad_chords_slang_asks_for_a_sad_progression():
    req = read_request("gimme dat sad vibe chords bro")
    assert req.intent == "progression_generation" and req.mood == "sad"


def test_taglish_with_no_chord_gets_the_english_only_reply(client):
    assert ask(client, "Anong chord ang madali?")["text"] == tutor.ENGLISH_ONLY_TEXT


def test_taglish_with_a_chord_still_shows_it(client):
    assert ask(client, "pa-help naman sa G chord")["displayChord"] == "G"


def test_am_i_playing_it_right_is_not_the_chord_am(client):
    d = ask(client, "Am I playing it right?")
    assert d["text"] == tutor.CHECK_PLAYING_TEXT


def test_how_hard_is_barre_explains_barre_chords():
    assert read_request("how hard is barre").intent == "concept"


def test_too_hard_after_a_chord_asks_for_an_easier_chord():
    req = read_request("it's too hard", {"kind": "lookup", "chord": "Bm"})
    assert req.advice == "easier_chord" and req.chords == ["Bm"]


def test_the_minor_one_after_a_minor_chord_says_it_is_already_minor(client):
    first = ask(client, "Show me Bm")
    d = ask(client, "what about the minor one", first["session_id"])
    assert d["text"].startswith("Bm is already a minor chord") and d["displayChord"] == "Bm"


def test_the_evaluated_version_keeps_the_old_routes(evaluated):
    assert read_request("What is the V of Eb?").intent == "chord_lookup"
    assert read_request("Explain I V vi IV in E").intent == "out_of_scope"
