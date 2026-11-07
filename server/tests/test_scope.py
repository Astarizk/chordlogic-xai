"""The messages that showed the problems of 2026-11-07: greetings, off-topic questions, chord lookups, and a progression
with named chords. Mock mode; test_intent.py covers how each message is read."""

import app_pipeline as ap
import pytest
import theory_facts as tf
import tutor
from conftest import ask
from engine import MockModel

DANDE = "I want to use D chord and E chord in a very happy progression. Can you give me and explain it to me?"


class Counting(MockModel):
    """The mock model, counting its calls: a fixed reply must not make any."""
    calls = 0

    def explanation(self, *args, **kwargs):
        Counting.calls += 1
        return super().explanation(*args, **kwargs)

    def progression(self, *args, **kwargs):
        Counting.calls += 1
        return super().progression(*args, **kwargs)


@pytest.fixture
def counted(client):
    import app as server

    real = server.STATE["engine"]
    server.STATE["engine"] = Counting()
    Counting.calls = 0
    yield client
    server.STATE["engine"] = real


def test_a_greeting_gets_the_welcome_with_no_model(counted):
    d = ask(counted, "hi")
    assert d["intent"] == "help" and d["model"] == "none" and Counting.calls == 0
    assert "FretBot" in d["text"] and "Show me a G chord" in d["text"]
    assert d["progression"] == [] and d["status"] == "ok"


@pytest.mark.parametrize("message", ["Tell me the pseudo legendaries in Pokemon and their base stat totals",
                                     "Make me a sandwich", "Give me a Pokemon list",
                                     "What is the best Pokemon in C major?"])
def test_an_off_topic_message_says_so_first_then_suggests_questions(counted, message):
    d = ask(counted, message)
    assert d["intent"] == "out_of_scope" and d["model"] == "none" and Counting.calls == 0
    assert d["text"].startswith("Sorry, that's outside what I can help with")
    assert "Give me a beginner chord progression" in d["text"] and d["displayChord"] is None


def test_the_beginner_f_comes_from_the_dictionary_with_no_model(counted):
    d = ask(counted, "can you show me a F chord?")
    assert d["intent"] == "chord_lookup" and d["model"] == "none" and d["status"] == "ok" and Counting.calls == 0
    assert d["displayChord"] == "F" and d["chord_shapes"]["F"]["frets"] == [-1, -1, 3, 2, 1, 1]
    assert "x x 3 2 1 1" in d["text"] and "1 3 3 2 1 1" in d["text"]


def test_a_lookup_talks_about_the_chord_not_a_progression(counted):
    d = ask(counted, "show me D chord")
    assert d["model"] == "none" and Counting.calls == 0 and d["chord_shapes"]["D"]["frets"] == [-1, -1, 0, 2, 3, 2]
    assert "x x 0 2 3 2" in d["text"] and "open chord" in d["text"]
    assert "progression" not in d["text"].lower() and "numeral" not in d["text"].lower()


def test_named_chords_get_a_full_progression_that_uses_them(client):
    d = ask(client, DANDE)
    assert d["intent"] == "progression_generation" and d["key"] == "A major"
    assert {"D", "E"} <= set(d["progression"]) and ap.check_progression(d["progression"], "A major") is None
    assert d["validation_report"]["schema_errors"] == [] and d["validation_report"]["final_errors"] == []


def test_a_model_list_with_the_named_chords_is_used(client):
    import app as server

    class Writes(MockModel):
        def progression(self, question, prefix, context=""):
            assert "uses D and E" in question["instruction"]
            return ' ["A", "D", "E", "A"], "explanation": "..."}'

    real = server.STATE["engine"]
    server.STATE["engine"] = Writes()
    try:
        d = ask(client, DANDE)
    finally:
        server.STATE["engine"] = real
    assert d["status"] == "ok" and d["model"] == "mock" and d["progression"] == ["A", "D", "E", "A"]
    assert d["roman_numerals"] == ["I", "IV", "V", "I"]


@pytest.mark.parametrize("written", ['["A", "D"]', '["A", "A", "A"]', '["A", "E", "F#m", "A"]',
                                     '["A", "D", "E", "A", "D", "E", "A", "D", "E"]'])
def test_lists_too_short_too_long_or_missing_a_chord_are_rejected(client, written):
    import app as server

    class Writes(MockModel):
        def progression(self, question, prefix, context=""):
            return " " + written

    real = server.STATE["engine"]
    server.STATE["engine"] = Writes()
    try:
        d = ask(client, DANDE)
    finally:
        server.STATE["engine"] = real
    report = d["validation_report"]["progression"]
    assert report["source"] == "fallback" and report["model_tries"] == 3 and len(report["rejected"]) == 3
    assert d["status"] == "safe_default" and d["progression"] == ["A", "D", "E"]
    assert "built this progression around them" in d["text"] and d["validation_report"]["schema_errors"] == []


def test_a_chord_outside_the_named_key_is_explained_and_the_reply_says_so(client):
    d = ask(client, "Give me a progression in C major with Eb")
    assert d["intent"] == "progression_explanation" and d["progression"] == ["Eb"] and d["key"] == "C major"
    assert "can't all go in one beginner progression" in d["text"]


def test_the_role_question_explains_the_chords_that_were_asked_about(client):
    d = ask(client, "What is the role of D in G D Em C in G major?")
    assert d["progression"] == ["G", "D", "Em", "C"] and d["roman_numerals"] == ["I", "V", "vi", "IV"]
    assert d["validation_report"]["question_type"] == "role"


def test_a_new_request_in_a_chat_writes_a_new_progression(client):
    first = ask(client, "Explain G D Em C in G major")
    d = ask(client, "Give me a beginner chord progression in G major and explain it.", first["session_id"])
    assert d["intent"] == "progression_generation" and d["validation_report"]["progression"]["model_tries"] >= 1


@pytest.mark.parametrize("text,prog,chords", [
    ("No barre chords are needed here, which makes it a great first progression.", ["F"], ["F"]),
    ("Start with the open shapes G, D, Em and C, then work on the barre chord D.", ["G", "D", "Em", "C"], ["D"]),
    ("D is a barre chord.", ["D"], ["D"]),
])
def test_wrong_shape_claims_are_found(text, prog, chords):
    assert [p["chord"] for p in tutor.shape_problems(text, prog)] == chords


@pytest.mark.parametrize("text,prog", [
    ("No barre chords are needed here.", ["G", "D", "Em", "C"]),
    ("F is a barre chord, so start slowly.", ["F"]),
    ("No barre chords are needed here.", []),
])
def test_right_shape_claims_pass(text, prog):
    assert tutor.shape_problems(text, prog) == []


def test_the_evaluated_checker_was_not_changed():
    # this false claim is what shape_problems adds; the paper's numbers were measured with the checker as it is
    question = tf.add_facts("key: F major; progression: F")
    assert tf.check("No barre chords are needed here.", question) == []


def test_a_rejected_shape_claim_is_retried_and_named(client):
    import app as server

    class Claims(MockModel):
        def explanation(self, question, context="", system=None, plain_text=False):
            return "No barre chords are needed here."

    real = server.STATE["engine"]
    server.STATE["engine"] = Claims()
    try:
        d = ask(client, "Explain F C in C major")
    finally:
        server.STATE["engine"] = real
    assert d["status"] == "safe_default" and d["validation_report"]["explanation"]["rejected"] == [["guitar_shape"]] * 3
    assert "No barre chords" not in d["text"]


def test_the_opening_and_closing_wrap_the_models_answer_unchanged(client):
    d = ask(client, "Explain G D Em C in G major")
    assert d["text"].startswith("Nice choice! G – D – Em – C is one of the most popular progressions in pop music.")
    assert d["explanation"] in d["text"] and d["text"].index(d["explanation"]) > 0
    assert d["text"].endswith("Start with G and D, then add Em and C when you're comfortable.")
    assert "barre" not in d["text"].split(d["explanation"])[1]


def test_a_barre_warning_appears_only_when_true(client):
    d = ask(client, "Explain G Bm Em C in G major")
    assert d["text"].endswith("Bm is a barre chord, so go easy on your hand.")
    assert d["explanation"] in d["text"]


def test_the_opening_names_a_pattern_only_when_it_is_that_pattern():
    assert "popular" in tutor.famous_pattern(["I", "V", "vi", "IV"])
    assert tutor.famous_pattern(["V", "V", "vi", "IV"]) is None
    assert "popular" in tutor.famous_pattern(["Imaj7", "V7", "vi7", "IVmaj7"])


def test_a_role_question_opens_with_the_chord_asked_about(client):
    d = ask(client, "What is the role of D in G D Em C in G major?")
    assert d["text"].startswith("Good question! Let's see what D does in G – D – Em – C.")


@pytest.mark.parametrize("key", ["C major", "G major", "D major", "A major", "E major", "F major", "A minor", "E minor"])
def test_what_the_program_writes_passes_the_checker(key):
    prog = ap.fallback_progression(key)
    req = type("R", (), {"focus": None, "uses_last": False})()
    nums = tutor.m21g.roman_numerals(prog, key)
    out = {"progression": prog, "roman_numerals": nums, "key": key, "report": {}}
    question = tf.add_facts(f"key: {key}; progression: {' - '.join(prog)}")
    for intent in ("progression_generation", "progression_explanation"):
        words = tutor.opening(intent, out, req) + " " + tutor.closing(intent, out)
        assert ap.explanation_problems(words, question, key) == [], words
        assert tutor.shape_problems(words, prog) == [], words


def test_rejected_reasons_are_logged(client, caplog):
    import logging

    class Claims(MockModel):
        def explanation(self, question, context="", system=None, plain_text=False):
            return "No barre chords are needed here."

    import app as server

    real = server.STATE["engine"]
    server.STATE["engine"] = Claims()
    try:
        with caplog.at_level(logging.INFO, logger="chordlogic"):
            ask(client, "Explain F C in C major")
    finally:
        server.STATE["engine"] = real
    assert any("guitar_shape" in r.getMessage() and "status=safe_default" in r.getMessage() for r in caplog.records)
