"""The messages that showed the problems of 2026-11-07: greetings, off-topic questions, chord lookups, and a progression
with named chords. Mock mode; test_intent.py covers how each message is read."""

import re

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


@pytest.mark.parametrize("message,group,first", [
    ("show me examples of barre chords", "barre", "F"), ("How do I play barre chords?", "barre", "F"),
    ("What are the easiest beginner chords?", "easy", "Em"), ("Show me all minor chords", "minor", "Am"),
    ("which chords are easy", "easy", "Em"), ("what chords should I learn first", "easy", "Em"),
])
def test_a_request_for_a_list_of_chords_shows_them_with_no_model(counted, message, group, first):
    d = ask(counted, message)
    assert d["intent"] == "chord_lookup" and d["model"] == "none" and Counting.calls == 0
    assert d["validation_report"]["chord_group"] == group and d["displayChord"] == first
    assert set(d["progression"]) <= set(d["chord_shapes"]) and "Hi! I'm FretBot" not in d["text"]
    for chord in d["progression"]:
        assert f"- {chord}" in d["text"]


def test_every_listed_group_matches_the_dictionary():
    for group, (chords, _, _) in tutor.CHORD_GROUPS.items():
        assert all(tutor.gc.shape(c) for c in chords), group
    assert all(tutor.gc.shape(c)["type"] == "barre" for c in tutor.CHORD_GROUPS["barre"][0])
    assert all(tutor.gc.shape(c)["type"] == "open" for c in tutor.CHORD_GROUPS["easy"][0])
    assert tutor.gc.shape("E7")["type"] == tutor.gc.shape("A7")["type"] == "open"


def test_a_question_starting_with_i_want_is_answered_not_thanked(counted):
    d = ask(counted, "I want to start learning, how do i start learning the acoustic guitar")
    assert d["intent"] == "help" and d["model"] == "none" and Counting.calls == 0
    assert d["text"].startswith("Great, welcome!") and "Em" in d["text"] and "Thanks for telling me" not in d["text"]


def test_a_rephrased_question_is_not_a_statement(client):
    d = ask(client, 'I want to specifically asked what the "Home Chord"')
    assert d["intent"] == "concept" and "Thanks for telling me" not in d["text"]
    assert ask(client, "I like country")["intent"] == "learner_note"


@pytest.mark.parametrize("message", ["how do I tune my guitar", "how do I hold a pick", "why do my strings buzz",
                                     "my guitar sings purple on tuesdays"])
def test_a_guitar_message_it_cannot_read_offers_guesses(counted, message):
    d = ask(counted, message)
    assert d["intent"] == "help" and Counting.calls == 0
    assert d["text"] == "I'm not sure what you mean. Did you mean:" and 2 <= len(d["suggestions"]) <= 3


def test_confusion_gets_a_reply_or_goes_back_to_the_last_progression(client):
    d = ask(client, "I don't understand")
    assert d["intent"] == "help" and d["text"].startswith("No problem")
    first = ask(client, "Explain G D Em C in G major")
    again = ask(client, "I don't understand", first["session_id"])
    assert again["intent"] == "progression_explanation" and again["progression"] == ["G", "D", "Em", "C"]


# ---- the glossary and the concept route ------------------------------------------------------------------------

class Writes(MockModel):
    """The mock model, writing the given explanations in turn and counting its calls."""

    def __init__(self, *texts):
        super().__init__()
        self.texts, self.calls = list(texts), []

    def explanation(self, question, context="", system=None, plain_text=False):
        self.calls.append(question)
        return self.texts[min(len(self.calls), len(self.texts)) - 1]


@pytest.fixture
def writes(client):
    import app as server

    real = server.STATE["engine"]

    def use(*texts):
        server.STATE["engine"] = Writes(*texts)
        return server.STATE["engine"]
    yield use
    server.STATE["engine"] = real


def test_every_glossary_entry_is_correct_and_every_concept_has_one():
    import intent
    from glossary import GLOSSARY

    assert {cid for cid, _ in intent.CONCEPTS} == set(GLOSSARY)
    for cid, entry in GLOSSARY.items():
        assert entry["definition"] and entry["does"], cid
        assert tutor.m21g.check_explanation(f"{entry['definition']} {entry['does']}", "C major") == [], cid
        assert intent.read_request(entry["next"]).intent != "out_of_scope", cid


@pytest.mark.parametrize("message", ["what is the home chord", 'I want to specifically asked what the "Home Chord"',
                                     'what specifically is the meaning of the "Home Chord". What does it do?'])
def test_a_concept_question_gets_the_glossary_answer_with_no_model(counted, message):
    from glossary import GLOSSARY

    d = ask(counted, message)
    assert d["intent"] == "concept" and d["model"] == "none" and d["status"] == "ok" and Counting.calls == 0
    assert d["explanation"] == f"{GLOSSARY['home']['definition']} {GLOSSARY['home']['does']}" and d["key"] is None
    assert d["text"].startswith("Good question!") and d["explanation"] in d["text"]
    assert d["text"].endswith('Try asking "What is the dominant?".')


@pytest.mark.parametrize("message,expected", [
    ("What is a capo", "capo"), ("what is a seventh chord", "seventh"), ("what is a dominant", "dominant"),
    ("What does subdominant mean?", "subdominant"), ("What is a key?", "key"), ("what is a scale", "scale"),
    ("What are Roman numerals?", "numerals"), ("What is the relative minor?", "relative"),
    ("what is a slash chord", "slash"), ("What is a chord?", "chord"), ("What is tension in music?", "tension"),
    ("What is the difference between major and minor chords?", "major_minor"), ("What is an open chord?", "open"),
    ("What is a barre chord?", "barre"), ("What is a chord progression?", "progression"),
])
def test_each_term_is_read_and_answered(counted, message, expected):
    d = ask(counted, message)
    assert d["validation_report"]["concept"] == [expected] and d["model"] == "none" and Counting.calls == 0


def test_the_concept_test_questions_are_all_read_as_their_terms():
    import concept_test
    import intent

    for message, expected, follow in concept_test.QUESTIONS:
        last = {"concept": ["home"], "progression": [], "key": None} if follow else None
        assert expected in intent.read_request(message, last).concepts, message


def test_a_named_key_adds_its_chords_to_the_answer(counted):
    d = ask(counted, "what is the dominant in G major?")
    assert d["key"] == "G major" and "the dominant is D" in d["text"] and Counting.calls == 0


def test_a_follow_up_gets_the_role_of_the_last_concept(counted):
    from glossary import GLOSSARY

    first = ask(counted, "what is the home chord")
    d = ask(counted, "what does it do?", first["session_id"])
    assert d["intent"] == "concept" and d["validation_report"]["follow_up"] is True and Counting.calls == 0
    assert d["explanation"] == GLOSSARY["home"]["does"] and d["text"].startswith("Sure, here's what it does.")
    more = ask(counted, "tell me more", first["session_id"])
    assert more["validation_report"]["concept"] == ["home"] and GLOSSARY["home"]["definition"] in more["text"]


def test_a_follow_up_after_a_progression_stays_on_the_progression(client):
    first = ask(client, "Explain G D Em C in G major")
    d = ask(client, "What does it do?", first["session_id"])
    assert d["intent"] == "progression_explanation" and d["progression"] == ["G", "D", "Em", "C"]


def test_a_follow_up_with_a_new_topic_is_not_a_follow_up(client):
    first = ask(client, "what is the home chord")
    assert ask(client, "who won the game", first["session_id"])["intent"] == "out_of_scope"


# ---- a wrong barre or capo tip is dropped, not retried ----------------------------------------------------------

GOOD = "G is I, the tonic, the home chord where the music feels at rest. D is V, the dominant. Em is vi, the relative minor."
QUESTION = tf.add_facts("key: G major; progression: G - D - Em")


@pytest.mark.parametrize("tip,kinds", [
    ("Practice tip: start with the open shapes G, D and Em, then work on the barre chord D.", "barre"),
    ("Then work on playing the V chord with a barre.", "barre"),
    ("Practice tip: then work on playing the progression as a barre chord.", "barre"),
    ("Then work on playing the full progression with a capo.", "capo"),
])
def test_a_wrong_tip_is_dropped_and_the_rest_kept(tip, kinds, caplog):
    import logging

    with caplog.at_level(logging.INFO, logger="chordlogic"):
        text, dropped = tutor.drop_wrong_tips(f"{GOOD} {tip}", QUESTION, "G major", ["G", "D", "Em"])
    assert text == GOOD and dropped == [tip]
    assert any(f"dropped sentence: {tip}" in r.getMessage() for r in caplog.records)


def test_a_sentence_with_another_problem_is_not_dropped():
    bad = "G is ii, and D is a barre chord."  # a wrong numeral too: this answer must be rejected, not trimmed
    text = f"{GOOD} {bad}"
    assert tutor.drop_wrong_tips(text, QUESTION, "G major", ["G", "D", "Em"]) == (text, [])


def test_nothing_is_dropped_from_a_clean_answer_or_a_true_tip():
    text = f"{GOOD} No barre chords are needed here."
    assert tutor.drop_wrong_tips(text, QUESTION, "G major", ["G", "D", "Em"]) == (text, [])


def test_nothing_is_dropped_when_too_little_is_left():
    text = "G is I, the tonic. Then work on playing it with a barre."
    assert tutor.drop_wrong_tips(text, QUESTION, "G major", ["G", "D", "Em"]) == (text, [])


def test_nothing_is_dropped_when_the_rest_still_fails():
    text = f"{GOOD} In this song, G rests. Then work on playing it with a barre."
    assert tutor.drop_wrong_tips(text, QUESTION, "G major", ["G", "D", "Em"]) == (text, [])


def test_a_barre_chord_tip_stays_when_a_barre_chord_is_there():
    question = tf.add_facts("key: C major; progression: C - F - G")
    text = "C is I, the tonic. F is IV, the subdominant. Start with the open shapes C and G, then work on the barre chord F."
    assert tutor.drop_wrong_tips(text, question, "C major", ["C", "F", "G"]) == (text, [])


def test_an_answer_with_a_wrong_tip_costs_no_retry_on_either_route(writes, client):
    tip = "Then work on playing the full progression with a capo."
    model = writes(f"Everything here is measured against the home chord of G major. G is I, the tonic. {tip}")
    d = ask(client, "Explain G D Em C in G major")
    assert d["status"] == "ok" and len(model.calls) == 1 and d["validation_report"]["dropped_sentences"] == [tip]
    assert tip not in d["text"] and "Want to try it?" in d["text"]
    model = writes(f"Everything here is measured against the home chord of G major. G is I, the tonic. {tip}")
    model.progression = lambda question, prefix, context="": ' ["G", "D", "Em", "C"]'  # every chord open
    g = ask(client, "Give me a beginner chord progression in G major")
    assert g["status"] == "ok" and len(model.calls) == 1 and g["validation_report"]["dropped_sentences"] == [tip]
    assert tip not in g["explanation"]


def test_a_rejected_answer_logs_its_start_and_end(writes, client, caplog):
    import logging

    start, end = "In this song, G is home. " + "G is the home chord. " * 40, "The very last words are here."
    writes(start + end)
    with caplog.at_level(logging.INFO, logger="chordlogic"):
        ask(client, "Explain G D Em C in G major")
    line = next(r.getMessage() for r in caplog.records if "rejected try" in r.getMessage())
    assert "In this song, G is home." in line and end in line and " ... " in line


@pytest.mark.parametrize("message,term", [("what is a tritone", "tritone"), ("What does arpeggio mean?", "arpeggio"),
                                          ("define hammer-on", "hammer-on")])
def test_an_unknown_term_says_so_and_suggests_others(counted, message, term):
    d = ask(counted, message)
    assert d["intent"] == "help" and Counting.calls == 0 and d["model"] == "none"
    assert d["text"].startswith(f'I don\'t know "{term}" yet') and "home chord" in d["text"]


def test_what_is_a_chord_comes_from_the_dictionary_and_music21(counted):
    d = ask(counted, "what is a G chord")
    assert d["intent"] == "concept" and d["model"] == "none" and Counting.calls == 0 and d["status"] == "ok"
    assert "G, B and D" in d["text"] and "major chord" in d["text"] and "3 2 0 0 0 3" in d["text"]
    assert d["displayChord"] == "G" and d["text"].startswith("Good question!") and "try it with" in d["text"]
    am = ask(counted, "What is an A minor")
    assert am["displayChord"] == "Am" and am["key"] == "A minor" and "A, C and E" in am["text"]
    assert "x 0 2 2 1 0" in am["text"] and "name of a key" in am["text"]


@pytest.mark.parametrize("chord", ["F", "Bb", "F#m", "Cmaj7", "G7", "Dm7", "C/E"])
def test_chord_facts_name_the_chords_real_notes(chord):
    text = tutor.chord_facts_text(chord)
    named = re.search(r"notes (.+?) played", text).group(1).replace(" and ", ", ").split(", ")
    assert {tf.PITCH_CLASS[n] for n in named} == tf.chord_pcs(chord)


def test_a_statement_gets_a_short_fixed_reply_about_what_was_said(counted):
    d = ask(counted, "I know G, C and D")
    assert d["intent"] == "learner_note" and d["model"] == "none" and Counting.calls == 0
    assert d["text"].startswith("Nice, you already know G, C and D.") and "C major" not in d["text"]
    assert ask(counted, "I like country")["text"].startswith("Country, great choice.")


@pytest.mark.parametrize("text,prog,kind", [
    ("See the chordonomicon for more.", ["G"], "internal_name"), ("I learned this from the dataset.", ["G"], "internal_name"),
    ("In this song, G is home.", ["G"], "in_this_song"),
    ("G has a different bass note.", ["G"], "bass_claim"),
    ("Then work on playing the V chord with a barre.", ["G", "D"], "barre_tip"),
    ("Then play the full progression with a capo.", ["G", "D"], "capo_tip"),
])
def test_the_live_checks_reject(text, prog, kind):
    assert kind in [p["type"] for p in tutor.live_problems(text, prog)]


@pytest.mark.parametrize("text", [
    "Then work on playing the V chord with a barre.", "Practice tip: then work on playing the progression as a barre chord.",
    "Start with G, then work on the barre chord D.", "Try a barre next.",
    "Then work on playing the full progression with a capo.", "Use a capo to make it easier.",
])
def test_a_wrong_tip_about_open_chords_is_still_rejected(text):
    assert tutor.live_problems(text, ["G", "D", "Em", "C"]) != []


@pytest.mark.parametrize("text", [
    "No barre chords are needed here, which makes it a great first progression to practice.",
    "You don't need a barre for any of these.", "These are all open shapes, so there is no barre to learn.",
    "You can play them without a barre.", "None of these needs a barre.",
    "You don't need a capo here.", "A capo raises the pitch of every string.",
])
def test_a_true_tip_about_open_chords_passes(text):
    assert tutor.live_problems(text, ["G", "D", "Em", "C"]) == []


def test_every_open_chord_barre_sentence_of_the_training_answers_passes():
    # the one sentence the Stage 2 answers use when every chord is open (1,963 times)
    text = "No barre chords are needed here, which makes it a great first progression to practice."
    assert tutor.live_problems(text, ["A", "D", "E", "Amaj7"]) == []


def test_a_rejected_try_is_logged_with_its_text(writes, client, caplog):
    import logging

    writes("Then work on playing the full progression with a capo.")
    with caplog.at_level(logging.INFO, logger="chordlogic"):
        ask(client, "Explain G D Em C in G major")
    lines = [r.getMessage() for r in caplog.records if "rejected try" in r.getMessage()]
    assert len(lines) == 3 and "capo_tip" in lines[0] and "with a capo" in lines[0]


@pytest.mark.parametrize("text,prog", [
    ("It feels wistful.", ["G", "D"]), ("G/B has a different bass note.", ["G/B"]),
    ("No barre chords are needed here.", ["G", "D"]), ("Then work on the barre chord F.", ["G", "F"]),
    ("A capo helps with these.", ["F", "Bm"]),
])
def test_the_live_checks_pass(text, prog):
    assert tutor.live_problems(text, prog) == []


def test_a_rejected_explanation_names_the_live_check(writes, client):
    writes("In this song, G is the home chord.")
    d = ask(client, "Explain G D Em C in G major")
    assert d["status"] == "safe_default" and d["validation_report"]["explanation"]["rejected"][0] == ["in_this_song"]


def test_live_checks_on_a_generated_progression_are_logged_by_name(writes, client, caplog):
    import logging

    writes("In this song, G is the home chord.")
    with caplog.at_level(logging.INFO, logger="chordlogic"):
        d = ask(client, "Give me a beginner chord progression in G major")
    assert d["status"] == "safe_default" and d["validation_report"]["live_checks_rejected"] == ["in_this_song"] * 3
    assert any("live_checks" in r.getMessage() and "in_this_song" in r.getMessage() for r in caplog.records)


# ---- beginner phrases, follow-ups in a new key, quotes and guesses ------------------------------------------------

@pytest.mark.parametrize("message", [
    "i have no prior language in guitar. please teach me", "teach me", "please teach me", "I'm a beginner", "im a beginner",
    "I am a complete beginner", "I'm new", "im new", "i have no experience", "I have no knowledge", "no knowledge of guitar",
    "never played before", "i never played", "where do I start", "where should i start", "help me learn",
    "help me learn guitar", "I don't know anything about guitar", "i dont know anything",
])
def test_a_beginner_gets_the_first_steps_guide(counted, message):
    d = ask(counted, message)
    assert d["intent"] == "help" and d["validation_report"]["topic"] == "start" and Counting.calls == 0
    assert d["text"].startswith("Great, welcome!")


@pytest.mark.parametrize("message", ["teach me math", "I'm new to the city", "i have no experience with cooking",
                                     "never played basketball", "help me learn french"])
def test_the_same_words_about_something_else_stay_out_of_scope(counted, message):
    assert ask(counted, message)["intent"] == "out_of_scope"


def test_teach_me_a_term_still_explains_the_term(client):
    assert ask(client, "teach me what a barre chord is")["validation_report"].get("concept") == ["barre"]


def after(client, first, second):
    return ask(client, second, ask(client, first)["session_id"])


@pytest.mark.parametrize("first,second,key,expected", [
    ("what is the roman numeral", "how about A major", "A major", ["I is A", "IV is D", "V is E", "vi is F#m"]),
    ("what is the home chord", "what about G major", "G major", ["the home chord is G"]),
    ("what is the dominant", "how about E minor", "E minor", ["the dominant is Bm", "as B instead", "back to Em"]),
    ("what is the dominant", "and in G", "G major", ["the dominant is D"]),
    ("what is the subdominant", "in D", "D major", ["the subdominant is G"]),
    ("what is the subdominant", "how about Am", "A minor", ["the subdominant is Dm"]),
    ("what is the relative minor", "what about D major", "D major", ["the relative minor is Bm"]),
    ("what is the relative minor", "how about A minor", "A minor", ["already a minor key", "relative major is C"]),
    ("what is a scale", "how about G major", "G major", ["The G major scale is G, A, B, C, D, E and F#"]),
    ("what is a scale", "how about A minor", "A minor", ["The A minor scale is A, B, C, D, E, F and G"]),
    ("what is a key", "how about the key of G", "G major", ["G major is a family", "Em"]),
])
def test_a_concept_follow_up_repeats_it_for_the_new_key(counted, first, second, key, expected):
    d = after(counted, first, second)
    assert d["intent"] == "concept" and d["key"] == key and Counting.calls == 0 and d["model"] == "none"
    assert d["text"].startswith(f"Sure, here it is in {key}.")
    for part in expected:
        assert part in d["explanation"]


@pytest.mark.parametrize("first", ["what is a capo", "what is a barre chord", "what is a chord"])
def test_a_term_that_does_not_change_with_the_key_says_so(counted, first):
    d = after(counted, first, "how about A major")
    assert d["intent"] == "concept" and d["explanation"].startswith("That one works the same in every key.")
    assert d["text"].startswith("Sure, here you go.")


@pytest.mark.parametrize("key", [f"{t} major" for t in ("C", "G", "D", "A", "E", "B", "F#", "Db", "Ab", "Eb", "Bb", "F")]
                         + [f"{t} minor" for t in ("A", "E", "B", "F#", "C#", "G#", "Eb", "Bb", "F", "C", "G", "D")])
def test_every_key_specific_answer_is_right_in_every_key(key):
    from glossary import GLOSSARY

    named = {"home", "subdominant", "dominant", "relative", "numerals", "key", "scale", "cadence"}
    for concept in GLOSSARY:
        sentence = tutor.key_sentence(concept, key)
        assert (sentence is not None) == (concept in named), concept
        if sentence:
            assert tutor.m21g.check_explanation(sentence, key) == [], (concept, sentence)
    chords = tf.key_chord_names(key, tf.KEY_CHORDS)
    assert chords[0] in tutor.key_sentence("home", key) and all(c in tutor.key_sentence("numerals", key) for c in chords)


def test_a_key_follow_up_after_a_progression_writes_a_new_one(client):
    d = after(client, "Give me a beginner chord progression in G major", "how about A major")
    assert d["intent"] == "progression_generation" and d["key"] == "A major"
    assert all(tf.in_key(c, "A major") for c in d["progression"])


def test_a_follow_up_after_a_chord_shows_the_new_chord(counted):
    d = after(counted, "show me G", "how about D")
    assert d["intent"] == "chord_lookup" and d["displayChord"] == "D" and d["chord_shapes"]["D"]["frets"][2] == 0
    assert after(counted, "show me G", "how about Am")["displayChord"] == "Am"
    assert after(counted, "show me G", "what about A major")["displayChord"] == "A"


def test_a_chord_shown_after_a_progression_is_what_the_follow_up_follows(client):
    first = ask(client, "Explain G D Em C in G major")
    ask(client, "show me G", first["session_id"])
    d = ask(client, "how about D", first["session_id"])
    assert d["intent"] == "chord_lookup" and d["displayChord"] == "D"
    assert ask(client, "Explain it", first["session_id"])["progression"] == ["G", "D", "Em", "C"]


def test_a_key_follow_up_with_nothing_before_it_still_answers(counted):
    d = ask(counted, "how about A major")
    assert d["intent"] == "concept" and d["displayChord"] == "A" and "name of a key" in d["text"]
    assert ask(counted, "how about D")["displayChord"] == "D"
    assert ask(counted, "how about pizza")["intent"] == "out_of_scope"


QUOTED = ('you said "In C major, I is C, IV is F, V is G and vi is Am. They let you describe a progression in any key with '
          'the same numbers, so you can move it to another key easily." what is the C major')


def test_a_long_quote_is_ignored(counted):
    d = ask(counted, QUOTED)
    plain = ask(counted, "what is the C major")
    assert d["intent"] == "concept" and d["key"] == "C major" and d["displayChord"] == "C" and Counting.calls == 0
    assert d["explanation"] == plain["explanation"] and "name of a key" in d["text"]
    curly = QUOTED.replace('said "', "said \u201c").replace('easily."', "easily.\u201d")
    assert ask(counted, curly)["explanation"] == plain["explanation"]


def test_a_short_quote_is_still_read(client):
    assert ask(client, 'what does "Home Chord" mean')["validation_report"]["concept"] == ["home"]
    assert ask(client, 'Can you explain to me what is the "own place relative to home?"')["validation_report"]["concept"] == ["home"]


def test_a_message_that_is_only_a_long_quote_is_still_read():
    import intent

    text = '"Give me a beginner chord progression in G major please"'
    assert intent.without_long_quotes(text) == text


def test_pasted_text_with_no_quote_marks_does_not_build_a_progression():
    import intent

    pasted = ("In C major, I is C, IV is F, V is G and vi is Am. They let you describe a progression in any key with the "
              "same numbers.")
    assert intent.read_request(pasted).must_include == []


@pytest.mark.parametrize("text,chords", [
    ("A progression with D and E", ["D", "E"]), ("a progression using G and C please", ["G", "C"]),
    ("I want to use D chord and E chord in a very happy progression", ["D", "E"]),
    ("a progression that includes Am and F", ["Am", "F"]),
])
def test_the_named_chords_route_still_works_without_a_verb(text, chords):
    import intent

    assert intent.read_request(text).must_include == chords


def test_guesses_come_from_the_recognised_words():
    import intent

    def guess(text):
        return tutor.guess_questions(text, intent.read_request(text))

    assert "What is a chord?" in guess("my chords taste strange")
    assert "What is a scale?" in guess("my notes are sleepy")
    assert all(len(guess(m)) <= 3 for m in ("guitar", "my chords taste strange", "strings"))


@pytest.mark.parametrize("message", ["my guitar sings purple on tuesdays", "my chords taste strange", "my notes are sleepy",
                                     "the fingers of my tempo", "that theory stuff", "G major"])
def test_every_guess_is_a_question_fretbot_can_answer(client, message):
    d = ask(client, message)
    assert d["suggestions"], message
    for question in d["suggestions"]:
        answer = ask(client, question)
        assert answer["intent"] != "out_of_scope" and not answer["suggestions"], question


def test_off_topic_messages_keep_the_scope_reply_with_no_guesses(counted):
    d = ask(counted, "Tell me the pseudo legendaries in Pokemon and their base stat totals")
    assert d["intent"] == "out_of_scope" and d["suggestions"] == [] and d["text"].startswith("Sorry")


def test_other_replies_have_no_guesses(counted):
    assert ask(counted, "hi")["suggestions"] == [] and ask(counted, "show me G")["suggestions"] == []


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


# ---- the review of the follow-ups and the beginner phrases
from app import STATE  # noqa: E402


@pytest.mark.parametrize("message,intent", [
    ("I'm new, give me a progression", "progression_generation"),
    ("I'm a beginner, give me a chord progression", "progression_generation"),
    ("teach me a chord progression", "progression_generation"),
    ("never played before, what should I practice", "help"),
])
def test_a_beginner_who_asks_for_something_gets_it(client, message, intent):
    assert ask(client, message)["intent"] == intent


@pytest.mark.parametrize("message", ["I\u2019m new", "I have no guitar experience", "i have no prior language in guitar",
                                     "i have no prior language in guitar. please teach me", "im a beginner",
                                     "I'm a newbie", "no knowledge of guitar"])
def test_more_ways_to_say_i_am_a_beginner(counted, message):
    d = ask(counted, message)
    assert d["validation_report"]["topic"] == "start"
    assert d["model"] == "none"


def test_a_key_follow_up_after_a_chord_question_asks_about_the_new_key_not_an_older_term(counted):
    sid = ask(counted, "what is the home chord")["session_id"]
    ask(counted, "what is A major", sid)
    d = ask(counted, "how about G major", sid)
    assert d["displayChord"] == "G"
    assert "G is the G major chord" in d["text"]


@pytest.mark.parametrize("second,expected", [("how about d", "D"), ("what about em", "Em"), ("in a", "A")])
def test_a_small_letter_follow_up_after_a_chord_shows_the_chord(counted, second, expected):
    assert after(counted, "show me G", second)["displayChord"] == expected


@pytest.mark.parametrize("message", ["how about d", "and a", "in a band", "how about you", "what about pizza"])
def test_follow_up_words_with_nothing_to_follow_stay_out_of_scope(counted, message):
    assert ask(counted, message)["intent"] == "out_of_scope"


@pytest.mark.parametrize("second", ["what about A major then", "how about the A major instead?", "and in A major",
                                    "in A major", "how about in the key of A major"])
def test_more_ways_to_name_the_new_key(counted, second):
    assert "In A major, the home chord is A" in after(counted, "what is the home chord", second)["text"]


@pytest.mark.parametrize("message", ['explain "G D Em C Am F" in G major', 'explain "G - D - Em - C - Am" in G major'])
def test_a_quoted_list_of_chords_is_not_ignored(client, message):
    assert ask(client, message)["intent"] == "progression_explanation"


def test_a_key_left_after_a_long_quote_offers_that_key(counted):
    d = ask(counted, 'what is "a really long quoted phrase with many words" in C major')
    assert d["suggestions"][0] == "What is C major?"


def test_a_pasted_answer_is_not_saved_as_something_about_the_learner(client):
    d = ask(client, 'you said "I know G, C and D and that is a lot of chords" what is the C major')
    assert d["intent"] == "concept"
    assert "known_chords" not in str(STATE["memory"].load_session_memory(d["session_id"]))


@pytest.mark.parametrize("first,second,check", [
    ("what is the roman numeral", "how about A major", "I is A"),
    ("what is the home chord", "what about G major", "the home chord is G"),
    ("what is the dominant", "how about E minor", "the dominant is Bm"),
])
def test_every_message_of_the_round_in_order(counted, first, second, check):
    sid = ask(counted, "hello")["session_id"]
    ask(counted, first, sid)
    assert check in ask(counted, second, sid)["text"]


def test_a_key_follow_up_gives_the_model_the_whole_request(client, monkeypatch):
    asked, real = [], tutor.Guarded.explanation

    def spy(self, question, system=None):
        asked.append(question["instruction"])
        return real(self, question, system)

    monkeypatch.setattr(tutor.Guarded, "explanation", spy)
    after(client, "give me a beginner chord progression in G major", "how about A major")
    assert asked[-1] == "Give me a beginner chord progression in A major and explain it."


# ---- a long quote that is the question itself

def test_a_long_quote_is_read_when_nothing_else_is_left(counted):
    d = ask(counted, 'what does "C major is its own place relative to home?" mean')
    assert d["intent"] == "concept" and d["key"] == "C major"
    assert d["validation_report"]["concept"] == ["home"]
    assert "In C major, the home chord is C." in d["text"]


def test_a_long_quote_is_still_ignored_when_there_is_a_real_question(counted):
    d = ask(counted, 'you said "In C major, I is C, IV is F, V is G and vi is Am." what is the C major')
    assert d["intent"] == "concept" and d["displayChord"] == "C"


# ---- misspelled guitar words

@pytest.mark.parametrize("word,target", [("chrod", "chord"), ("chordd", "chord"), ("guitr", "guitar"), ("guiter", "guitar"),
                                         ("progresion", "progression"), ("barrre", "barre"), ("fretbord", "fretboard")])
def test_one_wrong_letter_is_still_the_guitar_word(word, target):
    import intent
    assert target in intent.misspelled_music_words(f"something about {word}")


@pytest.mark.parametrize("word", ["chord", "pokemon", "choir", "chore", "chores", "chard", "barrel", "barge", "barren",
                                  "gutter", "quilt", "suitor", "regression", "chrd", "cord", "chrrodd"])
def test_other_words_are_not_read_as_misspellings(word):
    import intent
    assert intent.misspelled_music_words(word) == []


@pytest.mark.parametrize("message", ["chrod thingy for the sad one", "what is a chrod", "tell me about gutiar"])
def test_a_misspelled_message_gets_did_you_mean(counted, message):
    d = ask(counted, message)
    assert d["text"] == tutor.NOT_SURE_TEXT and len(d["suggestions"]) == 3 and d["model"] == "none"


def test_the_buttons_use_the_word_that_was_meant(client):
    assert ask(client, "chrod thingy for the sad one")["suggestions"][0] == "What is a chord?"


@pytest.mark.parametrize("message", ["what is pokemon", "tell me about the choir", "do my chores", "fix the gutter",
                                     "my barrel is broken", "what is a quilt"])
def test_near_words_that_are_not_about_guitar_stay_out_of_scope(counted, message):
    d = ask(counted, message)
    assert d["intent"] == "out_of_scope" and d["suggestions"] == []


@pytest.mark.parametrize("message", ["chrod thingy for the sad one", "what is a progresion"])
def test_every_button_of_a_misspelled_message_gets_a_real_answer(client, message):
    for question in ask(client, message)["suggestions"]:
        assert ask(client, question)["text"] != tutor.NOT_SURE_TEXT


# ---- cadence

def test_cadence_has_a_glossary_answer_with_no_model(counted):
    d = ask(counted, "what is a cadence")
    assert d["intent"] == "concept" and d["validation_report"]["concept"] == ["cadence"] and d["model"] == "none"
    assert "in C major, G goes to C" in d["text"]


@pytest.mark.parametrize("key,expected", [("A major", "goes from E (V) to A (I)"), ("E minor", "goes from B (V) to Em (i)")])
def test_cadence_follows_a_new_key(counted, key, expected):
    assert expected in after(counted, "what is a cadence", f"how about {key}")["text"]


# ---- the easy F

def test_the_closing_points_to_the_easy_f_not_the_full_barre():
    last = tutor.closing("progression_generation", {"progression": ["C", "F", "G"]})
    assert last.endswith("F has an easy version (x x 3 2 1 1), so start there.")
    assert "barre" not in last


def test_the_closing_still_warns_about_a_real_barre_chord():
    last = tutor.closing("progression_generation", {"progression": ["F", "Bm", "G"]})
    assert "Bm is a barre chord, so go easy on your hand." in last and "F has an easy version" in last


# ---- plain chords for a beginner

@pytest.mark.parametrize("before,after_", [
    (["Gmaj7", "Em7", "C", "D7"], ["G", "Em", "C", "D"]),
    (["G", "Gmaj7", "C", "D", "D7", "G"], ["G", "C", "D", "G"]),
    (["G/B", "C", "D"], ["G/B", "C", "D"]),
])
def test_plain_chords(before, after_):
    assert tutor.plain_chords(before) == after_


def write_chords(monkeypatch, chords):
    import engine
    monkeypatch.setattr(engine.MockModel, "progression", lambda self, q, p, context="": " " + __import__("json").dumps(chords) + ', "x": 1}')


def test_a_beginner_gets_plain_chords_and_the_explanation_matches(client, monkeypatch):
    write_chords(monkeypatch, ["Gmaj7", "Em7", "G", "Cmaj7", "D7", "Gmaj7"])
    d = ask(client, "give me a beginner chord progression in G major")
    assert d["progression"] == ["G", "Em", "G", "C", "D", "G"] and d["roman_numerals"] == ["I", "vi", "I", "IV", "V", "I"]
    assert "maj7" not in d["text"] and "D7" not in d["text"]
    assert d["validation_report"]["plain_chords"]["model_wrote"] == ["Gmaj7", "Em7", "G", "Cmaj7", "D7", "Gmaj7"]
    assert not d["safe_default_triggered"]


def test_too_few_chords_left_is_rejected_by_the_usual_check(client, monkeypatch):
    write_chords(monkeypatch, ["G", "Cmaj7", "G", "C7", "G"])
    d = ask(client, "give me a beginner chord progression in G major")
    assert d["validation_report"]["progression"]["source"] == "fallback"
    assert all("fewer than" in str(why) for why in d["validation_report"]["progression"]["rejected"])


@pytest.mark.parametrize("message", ["give me a progression with seventh chords in G major",
                                     "give me a progression in G major with 7th chords"])
def test_a_learner_who_asks_for_sevenths_keeps_them(client, monkeypatch, message):
    write_chords(monkeypatch, ["Gmaj7", "Em7", "Cmaj7", "D7"])
    assert ask(client, message)["progression"] == ["Gmaj7", "Em7", "Cmaj7", "D7"]


def test_chords_the_learner_names_stay_as_they_are(client):
    assert ask(client, "explain Gmaj7 Em7 Cmaj7 D7 in G major")["progression"] == ["Gmaj7", "Em7", "Cmaj7", "D7"]
    assert "D7" in ask(client, "give me a progression with D7 and G in G major")["progression"]


# ---- the mood the learner asks for

@pytest.mark.parametrize("mood,key,expected", [
    ("happy", "G major", "You asked for something happy. G major is a major key, which usually sounds bright and happy, so it fits."),
    ("sad", "E minor", "You asked for something sad. E minor is a minor key, which usually sounds softer and sadder, so it fits."),
    ("sad", "G major", "You asked for something sad, but G major is a major key, which usually sounds bright and happy. For a sadder sound, try E minor."),
    ("happy", "E minor", "You asked for something happy, but E minor is a minor key, which usually sounds softer and sadder. For a brighter sound, try G major."),
])
def test_the_mood_sentence(mood, key, expected):
    assert tutor.mood_sentence(mood, key) == expected


@pytest.mark.parametrize("key", [f"{t} major" for t in ("C", "G", "D", "A", "E", "F", "Bb", "Eb")] +
                         [f"{t} minor" for t in ("A", "E", "B", "D", "G", "C")])
def test_the_related_key_is_right_in_every_key(key):
    other = tutor.related_key(key)
    assert other.split()[1] != key.split()[1] and tutor.related_key(other).split()[0] == key.split()[0]


def test_a_sad_request_with_no_key_uses_a_minor(client):
    d = ask(client, "give me a sad progression")
    assert d["key"] == "A minor" and "(You did not name a key, so I used A minor.)" in d["text"]
    assert "You asked for something sad. A minor is a minor key" in d["text"]


def test_a_happy_request_with_no_key_stays_in_c_major(client):
    d = ask(client, "give me a happy progression for a beginner")
    assert d["key"] == "C major" and "You asked for something happy. C major is a major key" in d["text"]


def test_a_named_key_that_does_not_fit_says_so(client):
    d = ask(client, "give me a sad progression in G major")
    assert d["key"] == "G major" and "For a sadder sound, try E minor." in d["text"]


def test_no_mood_named_means_no_mood_sentence(client):
    d = ask(client, "give me a beginner chord progression in G major")
    assert "You asked for" not in d["text"] and "mood" not in d["validation_report"]


def test_a_mood_word_off_the_progression_route_is_not_read(client):
    import intent
    assert intent.read_request("why does G D Em C sound sad in G major").mood is None


def test_the_model_mood_sentence_is_removed_and_the_rest_stays(client, monkeypatch):
    import engine
    real = engine.MockModel.explanation

    def with_mood(self, question, context="", system=None, plain_text=False):
        return real(self, question, context, system, plain_text) + " The overall effect tends to sound wistful and longing."

    monkeypatch.setattr(engine.MockModel, "explanation", with_mood)
    d = ask(client, "give me a happy progression in G major")
    assert "wistful" not in d["text"] and "You asked for something happy" in d["text"]
    assert d["validation_report"]["mood"]["dropped"] == ["The overall effect tends to sound wistful and longing."]
    assert "wistful" in ask(client, "give me a progression in G major")["text"]


def test_a_named_chords_request_also_uses_the_mood(client):
    d = ask(client, "give me a happy progression with D and E")
    assert "You asked for something happy." in d["text"]


@pytest.mark.parametrize("text", ["A softer and sadder partner of the home chord is Em.", "Am adds color as vi."])
def test_a_sentence_about_one_chord_is_not_a_mood_sentence(text):
    assert not (tutor._MOOD_CLAIM_RE.search(text) and tutor._WHOLE_RE.search(text))


# ---- a seventh chord stays when it is the easier shape

@pytest.mark.parametrize("before,after_", [
    (["Em", "B7", "C", "D"], ["Em", "B7", "C", "D"]),
    (["G", "Bm7", "C", "D7"], ["G", "Bm7", "C", "D"]),
    (["C", "Fmaj7", "G7"], ["C", "Fmaj7", "G"]),
    (["Em7", "C#m7", "A7"], ["Em", "C#m", "A"]),
])
def test_a_seventh_stays_only_when_the_plain_chord_is_a_harder_shape(before, after_):
    assert tutor.plain_chords(before) == after_


def test_the_live_e_minor_list_keeps_b7(client, monkeypatch):
    write_chords(monkeypatch, ["Em", "C", "D", "Bm7", "Cmaj7", "B7", "Em", "Cmaj7"])
    d = ask(client, "give me a progression in E minor")
    assert d["progression"] == ["Em", "C", "D", "Bm7", "C", "B7", "Em", "C"]
    assert "B is a barre" not in d["text"]


def test_only_three_sevenths_in_the_dictionary_are_easier_than_their_plain_chord():
    roots = ["C", "C#", "Db", "D", "D#", "Eb", "E", "F", "F#", "Gb", "G", "G#", "Ab", "A", "A#", "Bb", "B"]
    sevenths = [r + q for r in roots for q in ("7", "maj7", "m7")]
    kept = {c for c in sevenths if tutor.gc.shape(c) and tutor.gc.shape(tutor.plain_name(c)) and not tutor.is_easier_as_plain(c)}
    assert kept == {"B7", "Bm7", "Fmaj7"}


# ---- false claims about every chord

@pytest.mark.parametrize("text,prog", [
    ("Everything here is a seventh chord in G major.", ["G", "C", "Am", "G", "C", "Am", "G"]),
    ("Everything here is a barre chord, so take your time.", ["Em", "G", "C", "Bm"]),
    ("All of these are open chords.", ["G", "C", "Bm"]),
    ("Every chord is a barre chord.", ["F", "G"]),
    ("They are all seventh chords.", ["G7", "C"]),
    ("These are all open shapes.", ["G", "F"]),
])
def test_a_false_claim_about_every_chord_is_found(text, prog):
    assert [p["type"] for p in tutor.live_problems(text, prog)] == ["false_claim"]


@pytest.mark.parametrize("text,prog", [
    ("Everything here is an open chord.", ["G", "C", "D"]),
    ("All of these are open chords, so you can practice the changes right away.", ["G", "D", "Em", "C"]),
    ("Everything here is a barre chord.", ["F#m", "Bm"]),
    ("Every chord is a seventh chord.", ["G7", "Cmaj7", "Am7"]),
    ("Not everything here is a barre chord.", ["G", "Bm"]),
    ("Everything here is measured against the home chord of G major.", ["G", "Bm"]),
    ("Play all the strings open.", ["G", "Bm"]),
    ("Each chord in this C major progression plays a part in a small story.", ["C", "F"]),
])
def test_a_true_claim_or_another_sentence_passes(text, prog):
    assert [p for p in tutor.live_problems(text, prog) if p["type"] == "false_claim"] == []


def add_sentence(monkeypatch, sentence):
    import engine
    real = engine.MockModel.explanation

    def with_sentence(self, question, context="", system=None, plain_text=False):
        return f"{sentence} {real(self, question, context, system, plain_text)}"

    monkeypatch.setattr(engine.MockModel, "explanation", with_sentence)


def test_the_live_barre_example_is_removed_and_the_rest_stays(client, monkeypatch):
    write_chords(monkeypatch, ["Em", "G", "C", "Bm"])
    add_sentence(monkeypatch, "Everything here is a barre chord, so take your time.")
    d = ask(client, "give me a progression in E minor")
    assert "Everything here is a barre chord" not in d["text"] and "Em is i" in d["text"]
    assert d["retry_count"] == 0 and not d["safe_default_triggered"]
    assert d["validation_report"]["dropped_sentences"] == ["Everything here is a barre chord, so take your time."]


def test_a_true_every_chord_claim_stays_in_the_answer(client, monkeypatch):
    write_chords(monkeypatch, ["G", "C", "D"])
    add_sentence(monkeypatch, "Everything here is an open chord.")
    assert "Everything here is an open chord." in ask(client, "give me a progression in G major")["text"]


def test_a_false_claim_with_too_little_left_gets_a_new_try(client, monkeypatch):
    import engine
    write_chords(monkeypatch, ["Em", "G", "C", "Bm"])
    monkeypatch.setattr(engine.MockModel, "explanation",
                        lambda self, q, context="", system=None, plain_text=False: "Everything here is a barre chord.")
    d = ask(client, "give me a progression in E minor")
    assert "Everything here is a barre chord" not in d["text"] and d["safe_default_triggered"]
    assert "false_claim" in d["validation_report"]["live_checks_rejected"]
