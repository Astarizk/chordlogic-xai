"""Chord list questions in many wordings ("Show me all the chords", "what are the hard chords?", "difficult chords"),
read with the words in chord_list_words.py, and questions that look alike but must still go to the model or to
another answer. The list always comes from the chord library;
the model only adds a short checked note before it. Mock mode, no GPU."""

import re

import pytest

import chord_library as lib
import tutor
from conftest import ask
from intent import read_request
from test_scope import Counting, counted  # noqa: F401  (the fixture that counts model calls)

ALL = {"level": None, "type": None, "shape": None, "key": None}


def chord_list(**flt):
    return {**ALL, **flt}


# (message, the filters it must be read with)
LIST_QUESTIONS = [
    # every chord
    ("Show me all the chords", chord_list()),
    ("Show me all the chords?", chord_list()),
    ("show me the list of chords", chord_list()),
    ("what chords do you know", chord_list()),
    ("What chords are there?", chord_list()),
    ("list every chord", chord_list()),
    ("give me all chords", chord_list()),
    ("Give me a list of chords", chord_list()),
    ("chord list pls", chord_list()),
    ("how many chords do you know?", chord_list()),
    ("which chords can I learn here", chord_list()),
    # typos
    ("show me all the chrods", chord_list()),
    ("lsit of cords", chord_list()),
    ("shwo me all chords", chord_list()),
    # by level
    ("what are the hard chords?", chord_list(level=3)),
    ("difficult chords", chord_list(level=3)),
    ("dificult chords pls", chord_list(level=3)),
    ("which chords are advanced", chord_list(level=3)),
    ("what are the toughest chords", chord_list(level=3)),
    ("easy chords", chord_list(level=1)),
    ("beginner chords", chord_list(level=1)),
    ("What are the easiest beginner chords?", chord_list(level=1)),
    ("which chords are easy", chord_list(level=1)),
    ("what chords should I learn first", chord_list(level=1)),
    ("medium chords", chord_list(level=2)),
    ("intermediate chords", chord_list(level=2)),
    ("Show me level 2 chords", chord_list(level=2)),
    ("beginner plus chords", chord_list(level=2)),
    # by type and shape
    ("show me minor chords", chord_list(type="m")),
    ("Show me all minor chords", chord_list(type="m")),
    ("all 7th chords", chord_list(type="7")),
    ("list all minor 7th chords", chord_list(type="m7")),
    ("what maj7 chords do you have", chord_list(type="maj7")),
    ("show all slash chords", chord_list(type="slash")),
    ("all major chords", chord_list(type="")),
    ("barre chords", chord_list(shape="barre")),
    ("show me examples of barre chords", chord_list(shape="barre")),
    ("any open chords?", chord_list(shape="open")),
    # mixed filters and keys
    ("show me the beginner minor chords", chord_list(level=1, type="m")),
    ("show all chords in G", chord_list(key="G major")),
    ("List all the chords in the key of Em", chord_list(key="E minor")),
    ("What chords are in D?", chord_list(key="D major")),
    ("what are the hardest chords in C major", chord_list(level=3, key="C major")),
]

# Messages that look like a chord list question but ask for something else. (message, intent they must get)
NOT_LIST_QUESTIONS = [
    ("give me a chord progression in G", "progression_generation"),
    ("what chords go with Am", "progression_generation"),
    ("give me chords for a sad song", "progression_generation"),
    ("give me chords in G", "progression_generation"),
    ("Give me a beginner progression in G major", "progression_generation"),
    ("Make a progression with C and F", "progression_generation"),
    ("I want to play guitar that starts with Em", "progression_generation"),
    ("Explain G D Em C in G major", "progression_explanation"),
    ("What comes after G C D in a country song?", "next_chord"),
    ("what are 7th chords?", "concept"),
    ("what are minor chords", "concept"),
    ("what is a chord", "concept"),
    ("What is a barre chord", "concept"),
    ("why are barre chords hard", "concept"),
    ("what does a minor chord mean", "concept"),
    ("what is the home chord", "concept"),
    ("how do I play F", "chord_lookup"),          # the chord dictionary shows F (no list)
    ("Show me a G chord", "chord_lookup"),
    ("Show me a barre chord", "chord_lookup"),    # one chord of a type: the examples answer
    ("how do I play barre chords?", "chord_lookup"),
    ("which of these chords is the hardest?", "help"),
]


@pytest.mark.parametrize("text, flt", LIST_QUESTIONS)
def test_a_chord_list_question_is_read_with_its_filters(text, flt):
    req = read_request(text, None, None, None, None)
    assert (req.intent, req.chord_group, req.chord_filter) == ("chord_lookup", "list", flt)


@pytest.mark.parametrize("text, intent", NOT_LIST_QUESTIONS)
def test_a_question_that_only_looks_like_a_list_is_not_one(text, intent):
    req = read_request(text, None, None, None, None)
    assert req.chord_group != "list" and req.intent == intent


def test_there_are_enough_wordings():
    assert len(LIST_QUESTIONS) >= 30 and len(NOT_LIST_QUESTIONS) >= 15


@pytest.mark.parametrize("text", ["give me a chord progression in G", "what chords go with Am",
                                  "Give me a beginner progression in G major", "Explain G D Em C in G major",
                                  "What comes after G C D in a country song?"])
def test_progression_questions_still_go_to_the_fine_tuned_model(counted, text):  # noqa: F811
    d = ask(counted, text)
    assert Counting.calls > 0 and d["model"] != "none"


def library_text(message):
    """The chord library's list for a message, with no model: what the list part of the answer must be."""
    req = read_request(message, None, None, None, None)
    return tutor.do_chord_list(req)["text"]


def test_show_me_all_the_chords_lists_all_60_with_the_models_note_first(counted):  # noqa: F811
    d = ask(counted, "Show me all the chords")
    assert d["intent"] == "chord_lookup" and d["model"] == "mock" and Counting.calls == 1
    report = d["validation_report"]
    assert report["source"] == "chord library" and report["explanation"]["source"] == "model"
    note, _, rest = d["text"].partition("\n\n")
    assert note.startswith("Great question!") and rest == library_text("Show me all the chords")
    for chord in lib.VOCABULARY:
        assert re.search(rf"(?<![A-Za-z#/]){re.escape(chord)}(?![A-Za-z0-9#])", rest), chord
    assert "Level 1 · Beginner (8 chords)" in d["text"] and "Level 3 · Early-intermediate (28 chords)" in d["text"]
    assert d["displayChord"] == "C" and d["relatedChords"] == ["D", "E", "G", "A", "Dm", "Em", "Am"]
    assert d["chord_level"] is None


def test_the_hard_chords_are_the_28_level_3_chords(counted):  # noqa: F811
    d = ask(counted, "what are the hard chords?")
    assert d["model"] == "mock" and Counting.calls == 1 and d["status"] == "ok"
    assert "\n\nHere are the Level 3 · Early-intermediate chords I can show you (28):" in d["text"]
    assert "barre chords, where one finger presses several strings" in d["text"]
    assert d["chord_level"] is None and len(d["progression"]) == 8
    assert 'ask me "Show me Bm"' in d["text"]


def test_barre_chords_start_with_the_easy_f_and_say_why(counted):  # noqa: F811
    d = ask(counted, "barre chords")
    assert d["displayChord"] == "F" and "I show its easy small version first" in d["text"]


def test_all_chords_in_a_key_lists_that_key(counted):  # noqa: F811
    d = ask(counted, "show all chords in G")
    assert d["model"] == "mock" and Counting.calls == 1
    assert d["progression"] == ["G", "Am", "Bm", "C", "D", "Em"] and d["key"] == "G major"
    assert d["roman_numerals"] == ["I", "ii", "iii", "IV", "V", "vi"]
    assert "- Bm (iii): Level 3" in d["text"]
    assert "Roman numerals (Music21)" in d["validation_report"]["explanation"]["checks"]


def test_a_filter_with_no_chords_says_so_with_no_model(counted):  # noqa: F811
    d = ask(counted, "what are the hardest chords in C major")
    assert d["model"] == "none" and Counting.calls == 0 and "I don't have any Level 3" in d["text"]
    assert d["suggestions"] == ["Show me all the chords"]


# ---- the model's note: checked, and it never changes the list ----------------------------------------------

LIST_MESSAGES = ["Show me all the chords", "what are the hard chords?", "easy chords", "Show me all minor chords",
                 "barre chords", "all 7th chords", "list all chords in G", "what chords are in Em?"]


class Inventing(Counting):
    """A model whose note names chords that are not in the list."""
    note = "These are great chords. Start with Cmaj9 and Dsus4. Then try Bbm7b5 slowly."

    def explanation(self, *args, **kwargs):
        Counting.calls += 1
        return self.note


class Offline(Counting):
    """The model is down (llama-server not running)."""

    def explanation(self, *args, **kwargs):
        Counting.calls += 1
        raise ConnectionRefusedError("llama-server is not running")


@pytest.fixture
def engine_as(client):
    import app as server

    real = server.STATE["engine"]

    def use(engine):
        server.STATE["engine"] = engine
        Counting.calls = 0
        return client
    yield use
    server.STATE["engine"] = real


@pytest.mark.parametrize("message", LIST_MESSAGES)
@pytest.mark.parametrize("engine", [Counting, Inventing, Offline])
def test_the_list_is_always_the_chord_librarys_list(engine_as, message, engine):
    d = ask(engine_as(engine()), message)
    assert d["intent"] == "chord_lookup" and d["text"].endswith(library_text(message))
    req = read_request(message, None, None, None, None)
    plain = tutor.do_chord_list(req)
    assert d["progression"] == plain["progression"] and d["roman_numerals"] == plain["roman_numerals"]


def test_an_invented_chord_in_the_note_is_caught_and_the_list_is_shown_alone(engine_as):
    d = ask(engine_as(Inventing()), "what are the hard chords?")
    assert Counting.calls == 2  # the first try and one retry
    assert "Cmaj9" not in d["text"] and "Dsus4" not in d["text"]
    assert d["text"] == library_text("what are the hard chords?")
    note = d["validation_report"]["explanation"]
    # version 2 also names the chords outside the study's 60 (Cmaj9, Dsus4)
    assert note["source"] == "fallback" and len(note["rejected"]) == 2
    assert all("chord_not_in_list" in kinds for kinds in note["rejected"])
    assert d["status"] == "safe_default" and d["model"] == "mock"


def test_a_chord_from_outside_the_filter_is_caught(engine_as):
    """Am is a real chord, but it is Level 1, so it does not belong in a note about the hard chords."""
    Inventing.note = "Barre chords take practice. Start with Am, it is the easiest. Go slowly."
    try:
        d = ask(engine_as(Inventing()), "what are the hard chords?")
    finally:
        Inventing.note = "These are great chords. Start with Cmaj9 and Dsus4. Then try Bbm7b5 slowly."
    assert "Am, it is the easiest" not in d["text"]


def test_a_bad_sentence_is_dropped_and_the_good_ones_stay(engine_as):
    Inventing.note = ("Barre chords take practice. Start with Bm, the shape you will use most. Cadd9 is fun too. "
                      "Press close to the fret and go slowly.")
    try:
        d = ask(engine_as(Inventing()), "what are the hard chords?")
    finally:
        Inventing.note = "These are great chords. Start with Cmaj9 and Dsus4. Then try Bbm7b5 slowly."
    assert Counting.calls == 1 and d["status"] == "ok"
    assert d["text"].startswith("Barre chords take practice. Start with Bm, the shape you will use most. Press close")
    assert "Cadd9" not in d["text"]
    assert d["validation_report"]["explanation"]["dropped_sentences"] == ["Cadd9 is fun too."]


def test_another_spelling_of_a_listed_chord_is_allowed():
    assert tutor.list_note_problems("Start with Bbm, then try A#m.", ["A#m"], "", None) == []
    assert tutor.list_note_problems("Keep the low E string quiet.", ["Bm"], "", None) == []


@pytest.mark.parametrize("sentence,kind", [("Bm is an open chord.", "guitar_shape"),
                                           ("Bm is a Level 1 chord.", "chord_level"),
                                           ("C is a barre chord.", "guitar_shape")])
def test_a_wrong_shape_or_level_claim_is_caught(sentence, kind):
    chords = ["Bm", "C"]
    assert kind in {p["type"] for p in tutor.list_note_problems(sentence, chords, "", None)}


def test_with_the_model_offline_the_list_is_shown_as_the_chord_library_only(engine_as):
    d = ask(engine_as(Offline()), "what are the hard chords?")
    assert d["model"] == "none" and d["status"] == "ok"
    assert d["text"] == library_text("what are the hard chords?")
    assert d["validation_report"]["explanation"]["source"] == "model_offline"
    assert d["validation_report"]["model_error"] == "ConnectionRefusedError"


def test_the_note_gets_a_small_token_limit_and_the_exact_chords(engine_as):
    seen = {}

    class Recording(Counting):
        def explanation(self, question, context="", system=None, plain_text=False, on_text=None, max_tokens=None):
            seen.update(question=question, max_tokens=max_tokens, system=system)
            return super().explanation(question, context, system, plain_text, on_text, max_tokens)

    ask(engine_as(Recording()), "what are the hard chords?")
    assert seen["max_tokens"] == tutor.LIST_NOTE_MAX_TOKENS and seen["system"] == tutor.teacher_prompt()
    listed = re.search(r"chords: ([^;]+)", seen["question"]["input"]).group(1).split(", ")
    assert listed == sorted(lib.chords_at_level(3), key=lib.VOCABULARY.index)
    assert '"what are the hard chords?"' in seen["question"]["instruction"]


# Sentences the real model wrote in the live test of 2026-12-04 that are not true for a chord list
@pytest.mark.parametrize("sentence,kind", [
    ("These are the chords from your song, played here without a bass note.", "song"),
    ("For barre chords, a barre is an open chord that you play with a barre, a long, flat piece of metal.",
     "wrong_meaning"),
    ("C, D and E are open chords, which means you press a single fret on the neck.", "wrong_meaning"),
    ("Practice tip: start with a capo on the first fret to make these easier.", "capo_tip"),
    ("This will sound wistful and calm.", "mood"),
])
def test_a_wrong_sentence_from_the_live_test_is_caught(sentence, kind):
    assert kind in {p["type"] for p in tutor.list_note_problems(sentence, ["C", "D", "E", "F"], "", None)}


def test_a_true_sentence_about_open_chords_passes():
    sentence = "C, D and E are open chords, which means some strings ring with no finger on them."
    assert tutor.list_note_problems(sentence, ["C", "D", "E"], "", None) == []


@pytest.mark.parametrize("sentence,kind", [
    ("Next, work on the barre chord F, which is open, with no finger on the bass note.", "guitar_shape"),
    ("The progression starts with F, so start with that one first.", "progression"),
])
def test_more_wrong_sentences_from_the_live_test_are_caught(sentence, kind):
    assert kind in {p["type"] for p in tutor.list_note_problems(sentence, ["F", "C7"], "", None)}


@pytest.mark.parametrize("sentence,chords", [
    ("Next, work on learning the F and Dmaj7 barre chords.", ["F", "Dmaj7"]),
    ("Start by practicing the open shape of C# before the full barre chord.", ["C#", "D#"]),
    ("Next, work on C#7, the only barre chord in this group.", ["C7", "C#7", "D#7"]),
])
def test_a_wrong_shape_in_a_list_of_names_is_caught(sentence, chords):
    assert "guitar_shape" in {p["type"] for p in tutor.list_note_problems(sentence, chords, "", None)}


def test_true_shape_sentences_pass():
    assert tutor.list_note_problems("Start with Dm, Em and Am, the open chords.", ["Dm", "Em", "Am", "Bm"], "", None) == []
    assert tutor.list_note_problems("Then work on the Bm and F#m barre chords.", ["Bm", "F#m"], "", None) == []
