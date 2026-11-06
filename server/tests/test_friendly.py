"""The beginner-friendly answers (friendly.py), built from a real conversation that felt too strict (2026-11-06)."""

from conftest import ask
from friendly import summary
from intent import find_keys, find_subject, read_request

BEGINNER = ("I am a beginner in music, i do not know what you are talking about with these progression. Can you "
            "atleast explain to me simply what is an A minor? Plus i am intrigued with the beginner progression in "
            "A minor (Am – F – G – E7 – Am – F – G – E7 (i – VI – VII – V7 – i – VI – VII – V7). Can you explain "
            "to me what this is")


def test_what_is_a_minor_is_a_concept_question(client):
    d = ask(client, "What is an A minor")
    assert d["intent"] == "concept" and d["model"] == "none" and d["displayChord"] == "Am"
    assert "the notes A, C and E" in d["text"] and "also the name of a key" in d["text"]


def test_a_minor_named_twice_adds_no_chord_a():
    assert [k for k, _ in find_keys("what is an A minor? ... progression in A minor (Am F)")] == ["A minor", "A minor"]
    r = read_request(BEGINNER)
    assert r.intent == "progression_explanation" and "A" not in r.chords and r.chords[:4] == ["Am", "F", "G", "E7"]
    assert (r.subject, r.subject_key) == ("Am", "A minor") and "numerals" in r.concepts


def test_the_beginner_message_is_acknowledged_and_answered_in_parts(client):
    d = ask(client, BEGINNER)
    t = d["text"]
    assert t.startswith("Got it, you're new to this, so I'll keep it simple.")
    assert "Am (A minor) is a chord" in t and "The Roman numerals (I, IV, V, vi" in t
    assert "In short: Am is home, F and G add color and E7 pulls you back to Am." in t
    assert d["validation_report"]["final_errors"] == []


def test_relative_to_home_gets_an_answer_not_a_repeat(client):
    first = ask(client, BEGINNER)
    d = ask(client, 'Can you explain to me what is the "own place relative to home?"', first["session_id"])
    assert d["intent"] == "concept" and d["model"] == "none"
    assert "home chord" in d["text"] and "In short:" not in d["text"]


def test_role_question_answers_directly_without_the_chord_description(client):
    first = ask(client, "Give me a progression in G major")
    chord = first["progression"][1]
    d = ask(client, f"What does {chord} do here?", first["session_id"])
    assert d["validation_report"]["question_type"] == "role"
    assert d["text"].startswith(f"In G major, {chord} is the ") and "is a chord: the notes" not in d["text"]


def test_numerals_are_explained_once_per_session(client):
    a = ask(client, "Give me a progression in G major")
    b = ask(client, "Give me a progression in D major", a["session_id"])
    assert "These Roman numerals count" in a["text"] and "These Roman numerals count" not in b["text"]


def test_summary_and_subject():
    assert summary(["Am", "F", "G", "E7"], "A minor") == \
        "In short: Am is home, F and G add color and E7 pulls you back to Am."
    assert find_subject("What is an A minor") == ("Am", "A minor")
    assert find_subject("What is a C chord?") == ("C", None)
    assert find_subject("what is a minor chord") == (None, None)
