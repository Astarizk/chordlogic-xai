"""The rule-based intent reader."""

import pytest

from intent import find_chords, find_key, infer_key, numerals_to_chords, read_request

CASES = [  # message, intent, key, chords
    ("Show me a C chord", "chord_lookup", None, ["C"]),
    ("How do I play Am?", "chord_lookup", None, ["Am"]),
    ("How do I play G major?", "chord_lookup", None, ["G"]),
    ("Give me a progression in G major", "progression_generation", "G major", []),
    ("Suggest an easy progression in A minor", "progression_generation", "A minor", []),
    ("A good progression in E minor please", "progression_generation", "E minor", []),
    ("Show me a chord progression", "progression_generation", None, []),
    ("Explain C G Am F", "progression_explanation", None, ["C", "G", "Am", "F"]),
    ("Explain I - V - vi - IV in A major", "progression_explanation", "A major", ["A", "E", "F#m", "D"]),
    ("What does V mean in D major?", "progression_explanation", "D major", []),
    ("What comes after C G Am?", "next_chord", None, ["C", "G", "Am"]),
    ("I know G, C and D", "learner_note", None, ["G", "C", "D"]),
    ("I like country", "learner_note", None, []),
    ("Hello!", "help", None, []),
    ("What is the weather today?", "out_of_scope", None, []),
    ("hi", "help", None, []),
    ("Hi there, FretBot", "help", None, []),
    ("G major", "help", "G major", []),
    ("Tell me the pseudo legendaries in Pokemon and their base stat totals", "out_of_scope", None, []),
    ("Hi, who won the game?", "out_of_scope", None, []),
    ("Give me a Pokemon list", "out_of_scope", None, []),
    ("Make me a sandwich", "out_of_scope", None, []),
    ("What is the best Pokemon in C major?", "out_of_scope", "C major", []),
    ("What is the color of the sky?", "out_of_scope", None, []),
    ("Give me something in G major", "progression_generation", "G major", []),
    ("can you show me a F chord?", "chord_lookup", None, ["F"]),
    ("show me D chord", "chord_lookup", None, ["D"]),
    ("Give me a G chord", "chord_lookup", None, ["G"]),
    ("Give me an explanation of C G Am F", "progression_explanation", None, ["C", "G", "Am", "F"]),
]


@pytest.mark.parametrize("text,intent,key,chords", CASES)
def test_read_request(text, intent, key, chords):
    r = read_request(text)
    assert (r.intent, r.key, r.chords) == (intent, key, chords)


def test_follow_ups_use_the_last_progression():
    last = {"key": "G major", "progression": ["G", "D", "Em", "C"]}
    r = read_request("Explain it", last)
    assert r.intent == "progression_explanation" and r.chords == last["progression"] and r.key == "G major"
    r = read_request("What does Em do here?", last)
    assert r.explanation_type == "role" and r.focus == "Em"
    assert read_request("What comes next?", last).intent == "next_chord"


@pytest.mark.parametrize("text", ["What is the role of D in G D Em C in G major?",
                                  "What does D do in G D Em C in G major?"])
def test_a_chord_list_is_not_read_as_a_key(text):
    r = read_request(text)
    assert (r.key, r.chords, r.focus, r.explanation_type) == ("G major", ["G", "D", "Em", "C"], "D", "role")


def test_short_key_names_still_work():
    assert read_request("Give me a progression in G").key == "G major"
    assert read_request("What comes after C G Am in C?").chords == ["C", "G", "Am"]


def test_a_new_progression_is_not_a_follow_up():
    last = {"key": "G major", "progression": ["D", "D", "Em", "C"]}
    r = read_request("Give me a beginner chord progression in G major and explain it.", last)
    assert r.intent == "progression_generation" and r.chords == [] and r.uses_last is False


def test_short_follow_ups_stay_on_topic():
    assert read_request("Explain it").intent == "help"  # nothing to explain yet
    assert read_request("Explain the war").intent == "out_of_scope"
    assert read_request("What does home mean?").intent == "concept"


@pytest.mark.parametrize("text,chords", [
    ("I want to use D chord and E chord in a very happy progression. Can you give me and explain it to me?", ["D", "E"]),
    ("Give me a progression with Am", ["Am"]),
    ("Make a progression using G and C", ["G", "C"]),
])
def test_named_chords_ask_for_a_new_progression(text, chords):
    r = read_request(text)
    assert (r.intent, r.must_include, r.chords) == ("progression_generation", chords, [])


def test_request_fields_win():
    r = read_request("Give me a progression", key="E minor", genre="rock", task_type="progression_generation")
    assert (r.intent, r.key, r.key_source, r.genre) == ("progression_generation", "E minor", "request", "rock")


def test_keys_and_chords():
    assert find_key("in the key of Bb")[0] == "Bb major"
    assert find_key("F sharp minor")[0] == "F# minor"
    assert find_key("in Em")[0] == "E minor"
    assert find_chords("A good song with the E string and D/F# and Bb") == ["D/F#", "Bb"]
    assert numerals_to_chords("ii - V - I", "C major") == ["Dm", "G", "C"]


def test_infer_key():
    assert infer_key(["C", "G", "Am", "F"]) == "C major"
    assert infer_key(["Am", "F", "C", "G"]) == "A minor"
    assert infer_key(["Em", "C", "G", "D"]) == "E minor"
    assert infer_key(["A", "D", "E"]) == "A major"


@pytest.mark.parametrize("text, required", [
    ("I want to play a guitar that starts with Bm and rest is G", ["Bm", "G"]),
    ("I want to play Bm then G", ["Bm", "G"]),
    ("I want to start with Em and then play C and G", ["Em", "C", "G"]),
])
def test_i_want_with_chords_and_an_order_builds_a_progression(text, required):
    req = read_request(text, None, None, None, None)
    assert req.intent == "progression_generation" and req.must_include == required


@pytest.mark.parametrize("text", ["I know G, C and D", "I want to play a guitar", "I want to play Bm",
                                  "I can play G then C"])
def test_other_statements_stay_notes(text):
    assert read_request(text, None, None, None, None).intent == "learner_note"


def test_the_built_progression_uses_the_named_chords(client):
    from conftest import ask
    d = ask(client, "I want to play a guitar that starts with Bm and rest is G")
    assert d["intent"] == "progression_generation" and {"Bm", "G"} <= set(d["progression"])


@pytest.mark.parametrize("text, key, genre", [
    ("Chord progression of Bm. Genre: rock", "B minor", "rock"),
    ("Chord progression of Bm", "B minor", None),
    ("progression for Am", "A minor", None),
    ("Give me a chord progression of Bm", "B minor", None),
    ("Chord progression of C", "C major", None),
    ("progression in E minor", "E minor", None),
])
def test_progression_of_one_chord_names_the_key(text, key, genre):
    req = read_request(text, None, None, None, None)
    assert (req.intent, req.key, req.genre) == ("progression_generation", key, genre)


@pytest.mark.parametrize("text, chords", [
    ("What is the chord progression of G, D, and G major", ["G", "D"]),
    ("Explain the progression of G D Em C", ["G", "D", "Em", "C"]),
])
def test_progression_of_a_chord_list_is_still_explained(text, chords):
    req = read_request(text, None, None, None, None)
    assert req.intent == "progression_explanation" and req.chords == chords


@pytest.mark.parametrize("text", ["Bm", "show me Bm", "what is Bm"])
def test_a_chord_alone_is_still_a_lookup(text):
    req = read_request(text, None, None, None, None)
    assert req.intent in ("chord_lookup", "concept") and "Bm" in (req.chords + [req.subject])


def test_a_rock_progression_of_bm_is_a_progression_with_the_genre_noted(client):
    from conftest import ask
    d = ask(client, "Chord progression of Bm. Genre: rock")
    assert d["intent"] == "progression_generation" and d["key"] == "B minor" and d["genre"] == "rock"
    assert d["status"] == "ok" and "genre_note" in d["validation_report"]


@pytest.mark.parametrize("text, key", [
    ("song in D major", "D major"), ("a song in A", "A major"), ("music in E minor", "E minor"),
    ("what chords go with G", "G major"), ("which chords go well with Am", "A minor"),
    ("chords that go with Em", "E minor"),
])
def test_a_song_in_a_key_or_chords_that_go_with_one_give_a_progression(text, key):
    req = read_request(text, None, None, None, None)
    assert (req.intent, req.key) == ("progression_generation", key)


@pytest.mark.parametrize("text, intent", [("what is G", "concept"), ("show me G", "chord_lookup")])
def test_one_chord_questions_are_unchanged(text, intent):
    req = read_request(text, None, None, None, None)
    assert req.intent == intent and req.chords == ["G"]


def test_starts_with_names_the_first_chord():
    req = read_request("I want to play guitar that starts with Bm", None, None, None, None)
    assert (req.intent, req.must_include, req.starts_with) == ("progression_generation", ["Bm"], "Bm")
    assert read_request("Give me a progression with D and E", None, None, None, None).starts_with is None


def test_a_progression_turns_around_to_start_on_the_chord():
    from tutor import start_on
    assert start_on(["G", "D", "Bm", "C"], "Bm") == ["Bm", "C", "G", "D"]
    assert start_on(["G", "D", "C"], "Bm") == ["G", "D", "C"]  # not in it: unchanged
    assert start_on(["G", "D", "C"], None) == ["G", "D", "C"]


@pytest.mark.parametrize("text, first", [("I want to play guitar that starts with Bm", "Bm"),
                                         ("I want to play guitar that starts with Em", "Em")])
def test_the_answer_starts_on_the_named_chord(client, text, first):
    from conftest import ask
    d = ask(client, text)
    assert d["intent"] == "progression_generation" and d["progression"][0] == first
    assert len(d["roman_numerals"]) == len(d["progression"])
    assert f"Chords: {first} " in d["text"]  # the shown list starts on it too


@pytest.mark.parametrize("text, group", [
    ("Show me a Barre chord", "barre"), ("give me a barre chord", "barre"), ("show a barre", "barre"),
    ("Show me an open chord", "easy"), ("Show me a seventh chord", "seventh"), ("Show me a 7th chord", "seventh"),
])
def test_one_chord_of_a_type_shows_examples(text, group):
    req = read_request(text, None, None, None, None)
    assert (req.intent, req.chord_group) == ("chord_lookup", group)


@pytest.mark.parametrize("text, intent, chords", [
    ("Show me the Dm chord", "chord_lookup", ["Dm"]), ("show me F", "chord_lookup", ["F"]),
    ("what is a barre chord", "concept", []), ("Show me a minor chord", "chord_lookup", ["Am"]),
])
def test_named_chords_and_what_is_questions_are_unchanged(text, intent, chords):
    req = read_request(text, None, None, None, None)
    assert (req.intent, req.chords, req.chord_group) == (intent, chords, None)


def test_show_me_a_barre_chord_answers_with_barre_shapes(client):
    from conftest import ask
    d = ask(client, "Show me a Barre chord")
    assert d["intent"] == "chord_lookup" and d["model"] == "none" and d["displayChord"]
    assert d["chord_shapes"][d["displayChord"]]["type"] == "barre"
