"""The problems found in the live test on 2026-12-05:
  1. "Show me a difficult chords" and other ways to ask for hard chords did not always give the hard chords.
  2. A progression with no key was always in C major.
  3. A guitar question with no fixed answer got "I'm not sure what you mean" instead of an answer.
  4. Follow-ups ("So what's next?", "How do I play it?", "Make it sadder") were refused as off-topic.
"""

import pytest

import tutor
from conftest import ask
from intent import read_request
from memory import learner_statements

# ---- 1. the same question in other words ------------------------------------------------------------------------

HARD_CHORD_ASKS = ["Show me a difficult chords", "Show me a difficult chord", "show me difficult chord",
                   "What are the difficult chords", "give me hard chords", "Give me a hard chord",
                   "which chords are hard", "Show me a challenging chord", "show me the hardest chord",
                   "I want to learn difficult chords", "difficult chords", "show me advanced chords"]


@pytest.mark.parametrize("message", HARD_CHORD_ASKS)
def test_every_way_of_asking_for_hard_chords_gives_level_3(message):
    req = read_request(message)
    assert req.intent == "chord_lookup" and req.chord_group == "list", message
    assert req.chord_filter["level"] == 3, message


@pytest.mark.parametrize("message", ["Show me an intermediate chord", "show me a medium chord"])
def test_a_middle_level_chord_gives_level_2(message):
    req = read_request(message)
    assert req.chord_group == "list" and req.chord_filter["level"] == 2


def test_an_easy_chord_still_gets_the_easy_examples():
    assert read_request("Show me an easy chord").chord_group == "easy"


def test_a_barre_chord_still_gets_the_barre_examples():
    assert read_request("Show me a barre chord").chord_group == "barre"


def test_show_me_a_difficult_chords_answers_with_the_hard_chords(client):
    d = ask(client, "Show me a difficult chords")
    assert d["intent"] == "chord_lookup" and d["progression"] and d["status"] == "ok"
    assert all(tutor.cl.chord_level(c) == 3 for c in d["progression"])


# ---- 2. no key named: not always C major --------------------------------------------------------------------------

def test_a_progression_with_no_key_is_not_always_c_major(client):
    keys = {ask(client, "Give me a chord progression")["key"] for _ in range(12)}
    assert keys <= set(tutor.DEFAULT_KEYS) and len(keys) > 1


def test_the_next_default_key_is_not_the_last_one(client):
    first = ask(client, "Give me a chord progression")
    second = ask(client, "Give me a chord progression", first["session_id"])
    assert second["key"] != first["key"]


def test_a_named_key_is_still_used(client):
    assert ask(client, "Give me a progression in D major")["key"] == "D major"


# ---- 3. a guitar question with no fixed answer goes to the model --------------------------------------------------

@pytest.mark.parametrize("message", ["How do I switch chords faster?", "how do I tune my guitar",
                                     "why do my strings buzz"])
def test_a_guitar_question_with_no_fixed_answer_goes_to_the_model(client, message):
    d = ask(client, message)
    assert d["status"] == "ok" and d["model"] == "mock" and d["text"] != tutor.NOT_SURE_TEXT
    assert d["validation_report"]["explanation"]["route"] == "chord_question"


def test_a_chord_question_answer_that_fails_the_guardrail_gets_the_safe_default(make_client):
    with make_client(mock_kind="broken") as c:
        d = ask(c, "How do I switch chords faster?")
    report = d["validation_report"]["explanation"]
    assert d["status"] == "safe_default" and d["text"] == tutor.NOT_SURE_TEXT and d["suggestions"]
    assert report["model_tries"] == 3 and all("outside_60_chords" in r for r in report["rejected"])


def test_the_chord_question_check_finds_chords_outside_the_60():
    facts, chords, key = tutor.chord_question_facts(read_request("how do I switch chords faster"), None)
    kinds = {p["type"] for p in tutor.chord_question_problems("Try Gmaj9 first.", facts, chords, key)}
    assert "outside_60_chords" in kinds
    assert not tutor.chord_question_problems("Start with Em and Am, then add C.", facts, chords, key)


def test_the_60_chords_count_bb_and_a_sharp_as_one_chord():
    import chord_library

    assert len(chord_library.VOCABULARY) == 60 and len(chord_library.STUDY_SOUNDS) == 60
    assert chord_library.in_study("Bb") and chord_library.in_study("A#") and chord_library.in_study("Db")
    assert chord_library.in_study("Bbmaj7") and not chord_library.in_study("Abmaj7")
    assert not chord_library.in_study("Ebm7") and not chord_library.in_study("Gmaj9")


@pytest.mark.parametrize("chord,near", [("Gmaj9", "Gmaj7"), ("Abmaj7", "G#"), ("Ebm7", "D#m"), ("Csus4", "C"),
                                        ("Cadd9", "C"), ("Bdim", "Bm"), ("D9", "D7"), ("Am9", "Am7")])
def test_the_nearest_chord_in_the_list(chord, near):
    import chord_library

    assert chord_library.nearest_study_chord(chord) == near


@pytest.mark.parametrize("message,near", [("Show me Gmaj9", "Gmaj7"), ("How do I play Ebm7?", "D#m"),
                                          ("Show me Abmaj7", "G#")])
def test_a_chord_outside_the_60_gets_the_nearest_chord(client, message, near):
    d = ask(client, message)
    assert "isn't in my beginner list of 60 chords" in d["text"] and d["displayChord"] == near
    assert d["model"] == "none" and d["suggestions"] == [f"Show me {near}"]


def test_the_guardrail_rejects_a_chord_outside_the_60():
    kinds = {p["type"] for p in tutor.live_problems("Try Ebm7 here, then Gmaj9.", ["C"])}
    assert "outside_60_chords" in kinds
    assert not tutor.live_problems("Try Bb here, then C.", ["C"])


def test_a_written_progression_outside_the_60_is_rejected():
    assert tutor.only_study_chords(' ["C", "Ebm7", "G"]') == ""
    assert tutor.only_study_chords(' ["C", "F", "G"]') == ' ["C", "F", "G"]'


def test_related_chords_stay_inside_the_60():
    import chord_library

    for chord in chord_library.VOCABULARY:
        assert all(chord_library.in_study(c) for c in tutor.related_chords(chord)), chord


def test_the_setting_gives_back_the_old_fixed_reply(client, monkeypatch):
    import settings

    monkeypatch.setattr(settings, "V2", False)
    d = ask(client, "How do I switch chords faster?")
    assert d["text"] == tutor.NOT_SURE_TEXT and d["model"] == "none"


def test_off_topic_messages_still_get_the_fixed_reply(client):
    d = ask(client, "Who won the basketball game?")
    assert d["intent"] == "out_of_scope" and d["model"] == "none"


# ---- 4. follow-ups use the last answer from session memory --------------------------------------------------------

def test_so_whats_next_after_show_me_gm_gives_the_next_chord(client):
    first = ask(client, "Show me Gm")
    d = ask(client, "So what's next?", first["session_id"])
    assert d["intent"] == "next_chord" and d["progression"][0] == "Gm" and len(d["progression"]) == 2
    assert "outside what I can help with" not in d["text"]


@pytest.mark.parametrize("message", ["So what's next?", "what comes next?", "and then?", "whats next"])
def test_next_follow_ups_after_a_chord(message):
    req = read_request(message, {"kind": "lookup", "chord": "C"})
    assert req.intent == "next_chord" and req.chords == ["C"], message


def test_next_follow_up_after_a_progression_uses_the_progression(client):
    first = ask(client, "Give me a progression in D major")
    d = ask(client, "So what's next?", first["session_id"])
    assert d["intent"] == "next_chord" and d["progression"][:-1] == first["progression"]


def test_how_do_i_play_it_shows_the_last_chord(client):
    first = ask(client, "Show me a C chord")
    d = ask(client, "How do I play it?", first["session_id"])
    assert d["intent"] == "chord_lookup" and d["displayChord"] == "C"


def test_the_minor_one_shows_the_minor_chord(client):
    first = ask(client, "Show me a C chord")
    d = ask(client, "What about the minor one?", first["session_id"])
    assert d["intent"] == "chord_lookup" and d["displayChord"] == "Cm"


def test_make_it_sadder_moves_to_the_relative_minor(client):
    first = ask(client, "Give me a progression in G major")
    d = ask(client, "Make it sadder", first["session_id"])
    assert d["intent"] == "progression_generation" and d["key"] == "E minor"


def test_an_easier_version_is_answered_not_refused(client):
    first = ask(client, "Give me a progression in D major")
    d = ask(client, "Can you show me an easier version?", first["session_id"])
    assert d["intent"] != "out_of_scope"


def test_a_follow_up_with_no_last_answer_is_still_off_topic(client):
    assert ask(client, "Make it sadder")["intent"] == "out_of_scope"


def test_and_then_inside_a_longer_message_is_not_a_next_chord_question():
    req = read_request("I want to start with Em and then play C and G")
    assert req.intent == "progression_generation"


# ---- the switch: CHORDLOGIC_V2=0 is the evaluated version, as it was before 2026-12-05 ---------------------------

def test_the_evaluated_version_reads_messages_as_before(evaluated):
    lookup = {"kind": "lookup", "chord": "Gm"}
    progression = {"kind": "progression", "key": "G major", "progression": ["G", "C", "D", "G"]}
    assert read_request("Show me a difficult chord").intent == "help"
    assert read_request("Give me a hard chord").intent == "progression_generation"
    assert read_request("So what's next?", lookup).intent == "out_of_scope"
    assert read_request("Make it sadder", progression).intent == "out_of_scope"
    assert read_request("What about the minor one?", {"kind": "lookup", "chord": "C"}).intent == "help"


def test_the_evaluated_version_answers_as_before(evaluated, client):
    assert ask(client, "Give me a chord progression")["key"] == "C major"
    assert ask(client, "give me a sad progression")["key"] == "A minor"
    d = ask(client, "How do I switch chords faster?")
    assert d["text"] == tutor.NOT_SURE_TEXT and d["model"] == "none"


def test_health_names_the_version(client, monkeypatch):
    import settings

    assert client.get("/api/health").json()["version"] == "v2"
    monkeypatch.setattr(settings, "V2", False)
    assert client.get("/api/health").json()["version"] == "evaluated"


# ---- version 2 with CHORDLOGIC_MODEL_NOTES=1: lookups and concepts get the model's checked note -------------------

@pytest.fixture
def notes_on(monkeypatch):
    import settings

    monkeypatch.setattr(settings, "MODEL_NOTES", True)


def test_by_default_a_lookup_and_a_concept_use_no_model(client):
    for message in ("Show me a G chord", "What is a capo?", "What is a Gm chord?"):
        d = ask(client, message)
        assert d["model"] == "none" and d["status"] == "ok", message
    assert ask(client, "Show me a G chord")["text"] == tutor.lookup_text("G")

def test_a_lookup_has_the_model_note_and_the_dictionary_shape(notes_on, client):
    d = ask(client, "Show me a G chord")
    assert d["model"] == "mock" and d["status"] == "ok" and d["displayChord"] == "G"
    assert d["text"].endswith(tutor.lookup_text("G")) and d["text"] != tutor.lookup_text("G")
    assert d["chord_shapes"]["G"]["frets"] == tutor.gc.shape("G")["frets"]


def test_a_lookup_note_that_fails_the_checks_leaves_the_dictionary_answer(notes_on, make_client):
    with make_client(mock_kind="broken") as c:
        d = ask(c, "Show me a G chord")
    assert d["status"] == "safe_default" and d["text"] == tutor.lookup_text("G")
    assert d["validation_report"]["explanation"]["model_tries"] == 3


def test_a_note_may_not_give_fret_numbers():
    facts = tutor.chord_facts(["G"])
    kinds = {p["type"] for p in tutor.note_problems("Press fret 3 with your ring finger.", facts, ["G"], None, False)}
    assert "numbers" in kinds


def test_a_concept_is_answered_by_the_model_from_the_glossary(notes_on, client):
    d = ask(client, "What is a capo?")
    assert d["intent"] == "concept" and d["model"] == "mock" and d["status"] == "ok"
    assert d["validation_report"]["explanation"]["source"] == "model"


def test_a_concept_answer_that_fails_gets_the_glossary_text(notes_on, make_client):
    with make_client(mock_kind="broken") as c:
        d = ask(c, "What is a capo?")
    assert d["status"] == "safe_default" and "capo" in d["text"].lower()


@pytest.mark.parametrize("key,sad,expected", [("G major", True, "E minor"), ("C major", True, "A minor"),
                                              ("F major", True, "D minor"), ("E major", True, "A minor"),
                                              ("E minor", False, "G major"), ("C# minor", False, "E major")])
def test_make_it_sadder_or_happier_picks_an_easy_key(key, sad, expected):
    assert tutor.easy_mood_key(key, sad) == expected


def test_make_it_sadder_after_e_major_says_which_key_it_chose(client):
    first = ask(client, "Give me a progression in E major")
    d = ask(client, "Make it sadder", first["session_id"])
    assert d["key"] == "A minor" and "I moved from E major to A minor" in d["text"]


def test_a_concept_answer_has_the_glossary_meaning_then_the_note(notes_on, client):
    d = ask(client, "What is a capo?")
    assert "A capo is a small clamp" in d["text"] and "Practice a little every day" in d["text"]
    assert d["text"].index("A capo is") < d["text"].index("Practice a little")


def test_a_lookup_note_may_not_invent_a_key():
    facts = tutor.chord_facts(["G"])
    kinds = {p["type"] for p in tutor.note_problems("G is the home chord of this key.", facts, ["G"], None, False)}
    assert "no_key_given" in kinds


def test_a_note_may_not_say_every_string_is_open():
    facts = tutor.chord_facts(["G"])
    assert tutor.note_problems("In G, every note is open, so it is simple.", facts, ["G"], None, False)


def test_so_whats_next_after_what_is_gm_gives_the_next_chord(client):
    first = ask(client, "What is Gm?")
    d = ask(client, "So what's next?", first["session_id"])
    assert d["intent"] == "next_chord" and d["progression"][0] == "Gm"


def test_what_is_a_gm_chord_keeps_the_dictionary_facts(client):
    d = ask(client, "What is a Gm chord?")
    assert "made of the notes G, Bb and D" in d["text"] and "3 5 5 3 3 3" in d["text"]


@pytest.mark.parametrize("message,chord", [("c chord pls", "C"), ("show me the g7 chord", "G7"), ("am chord", "Am"),
                                           ("f# chord", "F#")])
def test_a_chord_typed_in_lowercase_is_read(message, chord):
    req = read_request(message)
    assert req.intent == "chord_lookup" and req.chords == [chord]


def test_the_article_a_is_not_read_as_a_chord():
    assert read_request("show me a chord").chords == []


# ---- a wish that names a chord or a key is a task ----------------------------------------------------------------
# "I want to play Bm chord" was answered "Noted, I'll keep your goal in mind." instead of showing Bm.

WISH_LOOKUPS = [("I want to play Bm chord", "Bm"), ("i wanna learn G", "G"), ("teach me Am", "Am"),
                ("I need help with F", "F"), ("help me play C", "C"), ("I want to learn the Em chord", "Em"),
                ("I would like to play D7", "D7"), ("I'd like to learn the Bm chord", "Bm"), ("can I learn Cmaj7", "Cmaj7"),
                ("I need to learn E", "E"), ("I want to know how to play A", "A")]


@pytest.mark.parametrize("message,chord", WISH_LOOKUPS)
def test_a_wish_that_names_a_chord_shows_the_chord(message, chord):
    req = read_request(message)
    assert req.intent == "chord_lookup" and req.chords == [chord], message


@pytest.mark.parametrize("message,key", [("I'd like a progression in D", "D major"),
                                         ("I want a progression in G major", "G major"),
                                         ("I need a sad progression in A minor", "A minor")])
def test_a_wish_for_a_progression_gives_a_progression(message, key):
    req = read_request(message)
    assert req.intent == "progression_generation" and req.key == key


@pytest.mark.parametrize("message,key", [("I want to learn the chords in G major", "G major"),
                                         ("show me the chords in A minor", "A minor"),
                                         ("teach me the chords in D", "D major")])
def test_a_wish_for_the_chords_of_a_key_gives_the_list(message, key):
    req = read_request(message)
    assert req.chord_group == "list" and req.chord_filter["key"] == key


@pytest.mark.parametrize("message", ["I'd like to see the barre chords", "I want to see the barre chords"])
def test_a_wish_to_see_a_group_gives_the_list(message):
    req = read_request(message)
    assert req.chord_group == "list" and req.chord_filter["shape"] == "barre"


@pytest.mark.parametrize("message", ["I know G, C and D", "I like country", "I want to learn guitar",
                                     "I can't play barre chords"])
def test_a_statement_with_no_task_is_still_a_note(message):
    assert read_request(message).intent == "learner_note"


def test_i_want_to_play_bm_shows_bm_and_saves_the_goal(client):
    d = ask(client, "I want to play Bm chord")
    assert d["intent"] == "chord_lookup" and "Noted" not in d["text"]
    assert "Bm" in d["text"]
    assert ("current_goal", "The learner wants to play Bm chord.", 0.6) in learner_statements("I want to play Bm chord")


@pytest.mark.parametrize("message", ["I want to play Bm chord", "I need help with F", "I would like to play D7"])
def test_the_evaluated_version_keeps_its_old_reading(evaluated, message):
    assert read_request(message).intent == "learner_note"


# ---- "How to play <chord>" --------------------------------------------------------------------------------------

import chord_library  # noqa: E402
import guitar_chords as gc  # noqa: E402
import settings  # noqa: E402


@pytest.mark.parametrize("chord", chord_library.VOCABULARY)
def test_the_fingering_matches_the_dictionary_frets(chord):
    frets = gc.shape(chord)["frets"]
    entry = chord_library.chord_entry(chord)
    fingers = entry["fingerNumbers"]
    assert len(fingers) == 6
    for fret, finger in zip(frets, fingers):
        assert (finger == 0) == (fret <= 0), (chord, frets, fingers)  # a finger on every pressed string only
    for finger in range(1, 5):  # one finger presses one fret only
        assert len({frets[i] for i in range(6) if fingers[i] == finger}) <= 1, (chord, finger)
    lowest = min(f for f in frets if f > 0)
    assert all(frets[i] == lowest for i in range(6) if fingers[i] == 1), chord  # the index is on the lowest fret
    for barre in entry["barres"]:
        assert barre["fret"] == lowest and barre["finger"] == 1
        assert all(frets[i] >= barre["fret"] for i in range(barre["fromString"], barre["toString"] + 1)), chord


@pytest.mark.parametrize("chord", chord_library.VOCABULARY)
def test_every_chord_gets_how_to_play_steps_that_cover_its_frets(chord):
    text = tutor.how_to_play(chord)
    assert text.startswith(f"How to play {chord}:\n1. ")
    frets = gc.shape(chord)["frets"]
    for i, fret in enumerate(frets):
        if fret > 0:
            assert f"fret {fret}" in text
    assert "Strum from the" in text


def test_how_to_play_bm_gives_the_barre_and_each_finger():
    text = tutor.how_to_play("Bm")
    assert "1. Lay your 1st finger (index) flat across the 5th to 1st strings at fret 2 (a barre)." in text
    assert "Put your 3rd finger (ring) on the 4th string, fret 4." in text
    assert "Don't play the 6th string (x)." in text
    assert "Strum from the 5th string down to the 1st string." in text


def test_a_chord_without_a_fingering_gets_only_the_string_and_fret_steps():
    text = tutor.how_to_play("Ebm7")
    assert "finger" not in text and "Press the 5th string at fret 6." in text


@pytest.mark.parametrize("message", ["how to play Bm", "how do I play the Bm chord", "how to play bm", "How to play Bm",
                                     "how do you play bm", "how can i play the bm chord"])
def test_how_to_play_wordings_show_the_chord(message):
    req = read_request(message)
    assert req.intent == "chord_lookup" and req.chords == ["Bm"], message


def test_a_lookup_answer_has_the_how_to_play_steps(client):
    d = ask(client, "how to play Bm")
    assert "How to play Bm:" in d["text"] and "(a barre)" in d["text"]


def test_the_evaluated_version_has_no_how_to_play_steps(evaluated):
    assert "How to play" not in tutor.lookup_text("Bm")


# ---- Jay's model questions (2026-12-05) ---------------------------------------------------------------------------

LAST_G = {"key": "G major", "progression": ["G", "D", "Em", "C"], "kind": "progression"}


@pytest.mark.parametrize("message,intent", [
    ("Give me a happy progression in G major", "progression_generation"),
    ("Make a sad progression for a beginner", "progression_generation"),
    ("Give me a country progression in D", "progression_generation"),
    ("What comes after G D Em?", "next_chord"),
    ("I'm playing Am F C. What should I play next?", "next_chord"),
    ("Explain G D Em C in G major", "progression_explanation"),
    ("Why does D lead back to G?", "progression_explanation"),
])
def test_jays_model_questions_take_the_model_routes(message, intent):
    assert read_request(message).intent == intent, message


@pytest.mark.parametrize("message,advice,chords,key", [
    ("Why does Em sound sad in G major?", "why_chord", ["Em"], "G major"),
    ("Bm is too hard. What can I play instead?", "easier_chord", ["Bm"], None),
    ("How do I switch from G to C faster?", "switch", ["G", "C"], None),
    ("Which chords in G major should I learn first?", "learn_first", [], "G major"),
    ("What is the job of the V chord here?", "need_key", [], None),
])
def test_teacher_advice_questions_get_their_advice_route(message, advice, chords, key):
    req = read_request(message)
    assert (req.intent, req.advice, req.chords, req.key) == ("help", advice, chords, key)


def test_the_job_of_the_v_chord_after_a_progression_uses_its_key():
    req = read_request("What is the job of the V chord here?", LAST_G)
    assert (req.intent, req.numeral, req.key) == ("progression_explanation", "V", "G major")


def test_the_job_of_the_v_chord_in_a_named_key():
    req = read_request("What is the job of the V chord in G major?")
    assert (req.intent, req.numeral, req.key) == ("progression_explanation", "V", "G major")


@pytest.mark.parametrize("message", ["Make it easier", "make it more easy", "can you make it simpler"])
def test_make_it_easier_after_a_progression(message):
    req = read_request(message, LAST_G)
    assert (req.intent, req.key, req.easier) == ("progression_generation", "G major", True)


@pytest.mark.parametrize("chord,key,expected", [("Bm", "G major", ["D", "G"]), ("Bm", None, ["Bm7", "D", "G"]),
                                                ("F", None, ["Fmaj7", "Am", "Dm"])])
def test_easier_chords_share_notes_and_are_easier(chord, key, expected):
    assert tutor.easier_chords(chord, key) == expected


@pytest.mark.parametrize("key,expected", [("C major", "C major"), ("G major", "G major"), ("E major", "A major"),
                                          ("F major", "C major"), ("A minor", "A minor"), ("B minor", "E minor")])
def test_an_open_chords_only_key_keeps_the_key_when_it_has_open_chords(key, expected):
    assert tutor.open_key(key) == expected


def test_make_it_easier_gives_only_open_chords(client):
    first = ask(client, "Give me a progression in F major")
    d = ask(client, "Make it easier", first["session_id"])
    assert d["intent"] == "progression_generation" and d["key"] == "C major"
    assert tutor.all_open(d["progression"])


def test_bm_too_hard_answer_has_the_easier_chords(client):
    d = ask(client, "Bm is too hard. What can I play instead?")
    assert "Easier chords that share notes with it: Bm7" in d["text"] and d["progression"][0] == "Bm7"


def test_switch_answer_says_which_fingers_move(client):
    d = ask(client, "How do I switch from C to Am faster?")
    assert "From C to Am" in d["text"] and "stays on the" in d["text"]


def test_learn_first_lists_the_key_from_easiest_to_hardest(client):
    d = ask(client, "Which chords in G major should I learn first?")
    assert "from easiest to hardest: G," in d["text"] and d["text"].rstrip(".").endswith("Bm")


def test_need_key_asks_for_the_key(client):
    assert "Which key or progression do you mean?" in ask(client, "What is the job of the V chord here?")["text"]


@pytest.mark.parametrize("message", ["Bm is too hard. What can I play instead?", "How do I switch from G to C faster?",
                                     "Which chords in G major should I learn first?"])
def test_the_evaluated_version_has_no_advice_route(evaluated, message):
    assert read_request(message).advice is None


@pytest.mark.parametrize("message,key", [("Why does D lead back to G?", "G major"),
                                         ("Why does E7 resolve to Am?", "A minor"), ("Why does G go to C?", "C major")])
def test_the_chord_it_goes_back_to_is_home(message, key):
    req = read_request(message)
    assert req.intent == "progression_explanation" and req.key == key


def test_a_note_may_not_invent_a_fret_move():
    kinds = {p["type"] for p in tutor.note_problems("To go from G to C, you need to move C up a fret.", "", ["G", "C"],
                                                    None, False)}
    assert "fret_move" in kinds


# ---- open chords only: beginner, easy and sad progressions (Jay's choice, 2026-12-05) -----------------------------

@pytest.mark.parametrize("key,expected", [("D major", ["D", "A", "G"]), ("A minor", ["Am", "C", "G"]),
                                          ("C major", ["C", "G", "Am"]), ("G major", ["G", "D", "Em", "C"])])
def test_the_open_safe_default_leaves_out_the_barre_chords(key, expected):
    assert tutor.open_fallback(key) == expected


def test_a_key_whose_home_chord_is_a_barre_chord_has_no_open_safe_default():
    assert tutor.open_fallback("F major") is None and tutor.open_fallback("B minor") is None


@pytest.mark.parametrize("message", ["Make a sad progression for a beginner", "Give me a beginner progression in D",
                                     "Give me an easy progression in A minor", "Give me a simple progression in E major",
                                     "Give me a sad progression in B minor"])
def test_beginner_and_sad_progressions_use_only_open_chords(make_client, message):
    with make_client("broken") as c:  # every model try fails, so this is the Safe Default
        d = ask(c, message)
    assert d["status"] == "safe_default" and tutor.all_open(d["progression"]), (message, d["progression"])


def test_a_sad_progression_in_b_minor_moves_to_an_open_key_and_says_so(make_client):
    with make_client("broken") as c:
        d = ask(c, "Give me a sad progression in B minor")
    assert d["key"] == "E minor" and "so I moved from B minor to E minor, where every chord is an open chord" in d["text"]


def test_make_it_sadder_uses_only_open_chords(make_client):
    with make_client("broken") as c:
        first = ask(c, "Give me a progression in G major")
        d = ask(c, "Make it sadder", first["session_id"])
    assert d["key"] == "E minor" and tutor.all_open(d["progression"])


def test_a_model_progression_with_a_barre_chord_is_rejected_for_a_beginner():
    # the barre chord Bm is left out; with fewer than 3 open chords left, the try is rejected
    assert tutor.ap.read_progression(tutor.only_open_chords('["Em", "Am", "Bm", "C"]', [])) == ["Em", "Am", "C"]
    assert tutor.only_open_chords('["Em", "Bm", "Em", "Bm"]', []) == ""
    assert tutor.only_open_chords('["Em", "Am", "D", "C"]', []) != ""


def test_a_plain_progression_keeps_the_papers_safe_default(make_client):
    with make_client("broken") as c:
        d = ask(c, "Give me a progression in D major")
    assert d["progression"] == ["D", "A", "Bm", "G"]


def test_the_evaluated_version_keeps_barre_chords_for_beginners(evaluated, make_client):
    with make_client("broken") as c:
        d = ask(c, "Give me a beginner progression in D major")
    assert d["progression"] == ["D", "A", "Bm", "G"]


# ---- "What about hard chord recommendation" after a progression -------------------------------------------------

LAST_D = {"key": "D major", "progression": ["D", "G", "Bm", "A"], "kind": "progression"}
HARD_FOLLOW_UPS = ["What about hard chord recommendation", "what about hard chords",
                   "how about harder chord recommendation", "and some difficult chords?", "recommend me hard chords",
                   "harder ones?", "any hard chord suggestions?", "suggest some difficult chords",
                   "can you recommend a hard chord", "then some advanced chords", "What about challenging chords?"]


@pytest.mark.parametrize("message", HARD_FOLLOW_UPS)
def test_a_hard_chord_request_after_a_progression_gives_the_level_3_list(message):
    req = read_request(message, LAST_D)
    assert (req.intent, req.chord_group) == ("chord_lookup", "list"), message
    assert req.chord_filter["level"] == 3 and req.chord_filter["near_key"] == "D major", message


@pytest.mark.parametrize("message", HARD_FOLLOW_UPS)
def test_a_hard_chord_request_with_no_progression_gives_the_level_3_list(message):
    req = read_request(message)
    assert req.chord_group == "list" and req.chord_filter["level"] == 3, message


def test_make_it_easier_is_still_a_progression_follow_up():
    assert read_request("Make it easier", LAST_D).intent == "progression_generation"


def test_hard_chords_after_d_major_put_the_keys_chords_first(client):
    first = ask(client, "Give me a progression in D major")
    d = ask(client, "What about hard chord recommendation", first["session_id"])
    assert d["intent"] == "chord_lookup"
    assert "For your progression in D major, these Level 3" in d["text"]  # after the model's short note
    assert "Bm (vi)" in d["text"] and "F#m (iii)" in d["text"]
    assert d["progression"][:2] == ["F#m", "Bm"] or d["progression"][:2] == ["Bm", "F#m"]


@pytest.mark.parametrize("message", ["What about hard chord recommendation", "harder ones?"])
def test_the_evaluated_version_keeps_its_old_reading_of_recommendations(evaluated, message):
    req = read_request(message, LAST_D)
    assert req.chord_filter is None or "near_key" not in req.chord_filter
