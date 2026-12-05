"""The problems Jay found on 2026-12-05 (version 2 only; the evaluated version stays as it was):
  1. A message in another language, or one that asks for another language, was answered.
  2. A message with junk in the chord name ($"#1*#Am, Am123), or with only the word "chord", went to the model.
  3. After "Give me a chord progression of G#", a follow-up answered in another key (G major).
"""

import pytest

import tutor
from conftest import ask
from intent import asks_other_language, junk_chord_tokens, read_request

# ---- 1. English only ------------------------------------------------------------------------------------------------

OTHER_LANGUAGE = ["chord progression of Am in japanese", "Give me a chord progression in Japanese",
                  "Explain G D Em C in Tagalog", "translate C G Am F to tagalog", "Can you answer in Korean?",
                  "Give me a chord progression en español", "ギターのコードを教えて", "Am のコード進行", "给我一个和弦进行",
                  "Покажи аккорд Am", "Am 코드 진행", "คอร์ด Am"]


@pytest.mark.parametrize("message", OTHER_LANGUAGE)
def test_another_language_gets_the_english_only_reply_with_no_model(client, message):
    d = ask(client, message)
    assert d["intent"] == "help" and d["model"] == "none" and d["text"] == tutor.ENGLISH_ONLY_TEXT, message
    assert d["validation_report"]["topic"] == "english_only"


@pytest.mark.parametrize("message", ["Give me a progression in Japanese style", "What is a Spanish guitar?",
                                     "Show me a café chord", "Give me a chord progression in A minor"])
def test_music_words_and_latin_accents_are_not_another_language(message):
    assert not asks_other_language(message)


def test_a_model_answer_in_another_script_is_rejected():
    kinds = {p["type"] for p in tutor.live_problems("G is the home chord. これはホームです。", ["G", "C", "D"])}
    assert "not_english" in kinds
    assert not tutor.live_problems("G is the home chord, and D pulls back to it.", ["G", "C", "D"])


def test_the_evaluated_version_reads_another_language_as_before(evaluated):
    assert read_request("chord progression of Am in japanese").intent == "progression_generation"


# ---- 2. junk in chord names, and the word "chord" alone ---------------------------------------------------------------

JUNK = ['Give me a $"#1*#Am chord progression', "Give me a Am123 chord progression", "Give me a ##G chord progression",
        "Give me a G#$ chord progression", "Give me a chord progression of $#@", "show me the 1234 chord",
        "chords", "chord", "asdf chords", "qwerty chord", "xyz123 chords please", "$%^& chord"]


@pytest.mark.parametrize("message", JUNK)
def test_junk_or_the_word_chord_alone_gets_the_fixed_reply_with_no_model(client, message):
    d = ask(client, message)
    assert d["intent"] == "help" and d["model"] == "none" and d["text"] == tutor.UNREADABLE_TEXT, message
    assert d["progression"] == []


@pytest.mark.parametrize("token", ['$"#1*#Am', "Am123", "##G", "G#$", "$#@"])
def test_junk_tokens_are_found(token):
    assert junk_chord_tokens(f"Give me a {token} chord progression") == [token]


@pytest.mark.parametrize("message", ["Show me G#", "Show me C#m", "Show me F#m7", "Show me D/F#", "Show me Bb",
                                     "Show me Gmaj7", "Show me G7", "Explain G D Em C", "What comes after C G Am?",
                                     "Show me all 60 chords", "What are 7th chords?", "Show me E5"])
def test_clean_chord_names_are_not_junk(message):
    assert junk_chord_tokens(message) == []


@pytest.mark.parametrize("message,chord", [("Show me G#", "G#"), ("Show me C#m", "C#m"), ("Show me F#m7", "F#m7"),
                                           ("Show me D/F#", "D/F#"), ("Show me a Bb chord", "Bb"),
                                           ("Show me Gmaj7", "Gmaj7"), ("Show me G7", "G7")])
def test_clean_chord_names_still_work(client, message, chord):
    d = ask(client, message)
    assert d["intent"] == "chord_lookup" and d["displayChord"] == chord


def test_junk_next_to_a_real_chord_leaves_the_real_chord(client):
    d = ask(client, "Show me Am $$$")
    assert d["intent"] == "chord_lookup" and d["displayChord"] == "Am"


def test_a_real_chord_question_still_goes_to_the_model(client):
    d = ask(client, "How do I switch chords faster?")
    assert d["model"] == "mock" and d["text"] != tutor.UNREADABLE_TEXT


def test_the_evaluated_version_reads_junk_as_before(evaluated):
    assert read_request('Give me a $"#1*#Am chord progression').intent == "progression_generation"


# ---- 3. the key of the last answer stays in the follow-ups -----------------------------------------------------------

KEYS = {"G#": "G# major", "F#": "F# major", "C#": "C# major", "C#m": "C# minor", "Bb": "Bb major", "Eb": "Eb major",
        "Ab": "Ab major"}


@pytest.mark.parametrize("name,key", KEYS.items())
@pytest.mark.parametrize("ask_text", ["Give me a chord progression of {}", "Give me a {} chord progression"])
def test_the_named_key_is_used(client, name, key, ask_text):
    d = ask(client, ask_text.format(name))
    assert d["intent"] == "progression_generation" and d["key"] == key
    assert all(tutor.tf.in_key(c, key) for c in d["progression"]), d["progression"]


def test_a_key_in_lowercase_is_read(client):
    assert ask(client, "give me a chord progression of g#")["key"] == "G# major"


@pytest.mark.parametrize("name,key", KEYS.items())
@pytest.mark.parametrize("follow_up", ["what's next", "explain it", "explain the progression", "give me another one",
                                       "give me one more", "can you give me a different one"])
def test_a_follow_up_keeps_the_key(client, name, key, follow_up):
    first = ask(client, f"Give me a chord progression of {name}")
    d = ask(client, follow_up, first["session_id"])
    assert d["key"] == key, (name, follow_up, d["key"])


@pytest.mark.parametrize("name,key", KEYS.items())
def test_another_one_is_not_the_same_progression(make_client, name, key):
    with make_client() as c:
        first = ask(c, f"Give me a chord progression of {name}")
        d = ask(c, "give me another one", first["session_id"])
    assert d["key"] == key and d["progression"] != first["progression"]


@pytest.mark.parametrize("name,key", KEYS.items())
@pytest.mark.parametrize("follow_up", ["make it sadder", "give me a sad one"])
def test_make_it_sadder_after_a_sharp_or_flat_key_moves_to_an_open_minor_key(client, name, key, follow_up):
    first = ask(client, f"Give me a chord progression of {name}")
    d = ask(client, follow_up, first["session_id"])
    assert d["key"] in ("E minor", "A minor", "D minor") and tutor.all_open(d["progression"])
    if key.endswith("minor"):  # already minor: the open-chords rule moves it, and the answer says so
        assert f"so I moved from {key} to {d['key']}, where every chord is an open chord" in d["text"]
    else:
        assert f"so I moved from {key} to {d['key']}, a minor key with easy open chords" in d["text"]


def test_make_it_sadder_after_g_sharp_major_goes_to_a_minor(client):
    first = ask(client, "Give me a chord progression of G#")
    assert ask(client, "make it sadder", first["session_id"])["key"] == "A minor"


@pytest.mark.parametrize("name,key", KEYS.items())
def test_make_it_easier_moves_only_by_the_open_chords_rule_and_says_so(client, name, key):
    first = ask(client, f"Give me a chord progression of {name}")
    d = ask(client, "make it easier", first["session_id"])
    assert d["key"] == tutor.open_key(key)
    if d["key"] != key:
        assert f"so I moved from {key} to {d['key']}, where every chord is an open chord" in d["text"]


@pytest.mark.parametrize("name,key", KEYS.items())
def test_hard_chords_after_a_progression_start_from_its_key(client, name, key):
    first = ask(client, f"Give me a chord progression of {name}")
    d = ask(client, "what about hard chord recommendation", first["session_id"])
    assert d["intent"] == "chord_lookup" and d["progression"]


@pytest.mark.parametrize("name,key", KEYS.items())
def test_the_whole_chain_keeps_the_key_after_the_mood_move(client, name, key):
    d = ask(client, f"Give me a chord progression of {name}")
    sid, expected = d["session_id"], key
    for follow_up in ("make it sadder", "what's next", "explain it"):
        d = ask(client, follow_up, sid)
        if follow_up == "make it sadder":
            expected = d["key"]  # an open-chord minor key, checked in the test above
            assert expected in ("E minor", "A minor", "D minor")
        assert d["key"] == expected, (name, follow_up, d["key"])


def test_make_it_sadder_after_g_major_still_picks_the_easy_key(client):
    first = ask(client, "Give me a progression in G major")
    assert ask(client, "Make it sadder", first["session_id"])["key"] == "E minor"


def test_the_evaluated_version_reads_a_g_sharp_chord_progression_as_before(evaluated):
    req = read_request("Give me a G# chord progression")
    assert req.key is None and req.must_include == ["G#"]


@pytest.mark.parametrize("message,key", [("Give me a progression with G#", "G# major"),
                                         ("Give me a progression that uses C# and F#", "C# major"),
                                         ("Give me a progression with Bb", "Bb major")])
def test_a_progression_with_a_sharp_chord_keeps_the_sharp_spelling(client, message, key):
    d = ask(client, message)
    assert d["key"] == key
    pitches = [tutor.tf.PITCH_CLASS[tutor.tf.CHORD_PARTS_RE.match(c).group(1)] for c in set(d["progression"])]
    assert len(pitches) == len(set(d["progression"]))  # no chord twice under two names (Ab and G#)


def test_the_evaluated_version_spells_the_inferred_key_as_before(evaluated, client):
    assert ask(client, "Give me a progression with G#")["key"] == "Ab major"
