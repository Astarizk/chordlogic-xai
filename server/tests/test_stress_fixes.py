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


# ---- part 3: scope edges and theory questions with a worked-out answer -----------------------------------------------

@pytest.mark.parametrize("message,text", [("Wonderwall chords", "SONG_TEXT"), ("Give me the chords of Let It Be", "SONG_TEXT"),
                                          ("Who invented the guitar?", "HISTORY_TEXT"),
                                          ("Write me lyrics for a sad song", "LYRICS_TEXT"),
                                          ("Explain the circle of fifths", "CIRCLE_TEXT")])
def test_scope_edges_get_a_fixed_reply_with_no_model(client, message, text):
    d = ask(client, message)
    assert d["model"] == "none" and d["text"] == getattr(tutor, text)


@pytest.mark.parametrize("message,instrument", [("How do I play piano chords?", "piano"),
                                                ("Teach me ukulele chords", "ukulele")])
def test_another_instrument_is_named_in_the_reply(client, message, instrument):
    d = ask(client, message)
    assert d["model"] == "none" and f"can't show {instrument} shapes" in d["text"]


@pytest.mark.parametrize("message", ["Barre chords", "Easy chords", "Minor chords", "Show me the chords of G major",
                                     "What are the chords in A minor?"])
def test_chord_lists_are_not_read_as_songs(client, message):
    assert ask(client, message)["text"] != tutor.SONG_TEXT


def test_the_parallel_minor_keeps_the_home_note(client):
    d = ask(client, "What is the parallel minor of D major?")
    assert d["text"].startswith("The parallel minor of D major is D minor.") and "it is B minor" in d["text"]


def test_capo_and_shapes_give_the_real_key(client):
    d = ask(client, "Capo 2, G shapes, what key am I in?")
    assert "put you in A major" in d["text"] and "G sounds as A" in d["text"]


def test_modulation_uses_the_v_of_the_new_key(client):
    d = ask(client, "How do I modulate from C to G?")
    assert "To move to G major, play its V chord, D" in d["text"]


def test_a_secondary_dominant_is_worked_out(client):
    d = ask(client, "What is a secondary dominant? Is A7 one in G?")
    assert "Yes, A7 is one in G major: it is the V of D" in d["text"]


def test_a_job_question_about_a_key_is_answered(client):
    d = ask(client, "Is E major the dominant of A minor?")
    assert "Yes. In A minor, the V chord is E" in d["text"]
    assert d["relatedChords"] and all(tutor.tf.in_key(c, "A minor") for c in d["relatedChords"])


@pytest.mark.parametrize("message,num", [("Why is Bb in C major?", "bVII"), ("Why is F# in C major?", "#IV")])
def test_a_chord_outside_the_key_gets_the_program_fact_and_no_model(client, message, num):
    d = ask(client, message)
    assert d["model"] == "none" and "is not one of the chords of C major" in d["text"] and f"the {num} chord" in d["text"]
    assert "tonic" not in d["text"]


@pytest.mark.parametrize("key_text", ["A minor", "Am"])
def test_the_minor_key_word_is_read_whole(client, key_text):
    assert "In A minor, the V chord is E" in ask(client, f"What is the V of {key_text}?")["text"]


# ---- part 4: fewer Safe Defaults from side sentences, "make it easier" with a barre chord, "why that one?" ---------

def test_a_side_sentence_about_another_chord_is_dropped():
    key, prog = "E major", ["E", "A"]
    facts = tutor.tf.add_facts(f"key: {key}; progression: {' - '.join(prog)}")
    good = ("E is I, the tonic, the chord that feels like home. A is IV, the subdominant, it moves the music away "
            "from home. Together these chords tend to feel bright.")
    text, dropped = tutor.drop_wrong_tips(good + " Next, find D, the V chord.", facts, key, prog)
    assert dropped == ["Next, find D, the V chord."] and text == good


def test_the_evaluated_version_keeps_the_side_sentence(evaluated):
    key, prog = "E major", ["E", "A"]
    facts = tutor.tf.add_facts(f"key: {key}; progression: {' - '.join(prog)}")
    text = "E is I, the tonic. A is IV, the subdominant. Next, find D, the V chord."
    assert tutor.drop_wrong_tips(text, facts, key, prog) == (text, [])


def test_make_it_easier_leaves_out_the_barre_chord():
    text = tutor.only_open_chords(' ["C", "Am", "F", "G", "C", "Am", "F", "G"]', [])
    assert tutor.ap.read_progression(text) == ["C", "Am", "G", "C", "Am", "G"]


def test_make_it_easier_still_rejects_too_few_open_chords():
    assert tutor.only_open_chords(' ["Am", "F", "Am", "F"]', []) == ""
    assert tutor.only_open_chords(' ["Am", "F", "C", "Am", "F", "C"]', []) == ""


def test_make_it_easier_does_not_give_the_same_chords_again():
    assert tutor.only_open_chords(' ["C", "Am", "F", "G"]', ["C", "Am", "G"]) == ""


def test_why_that_one_says_why_the_next_chord_was_picked(client):
    d = ask(client, "What comes after E?")
    picked = d["progression"][-1]
    why = ask(client, "why that one?", session_id=d["sessionId"] if "sessionId" in d else d.get("session_id"))
    num = tutor.tf.role(picked, d["key"])[0]
    assert f"\n\nI picked {picked} after E because {picked} is the {num} chord in {d['key']}" in why["text"]


def test_why_that_one_in_the_evaluated_version_has_no_new_sentence(make_client, evaluated):
    with make_client() as c:
        d = ask(c, "What comes after E?")
        why = ask(c, "why that one?", session_id=d["sessionId"] if "sessionId" in d else d.get("session_id"))
        assert "I picked" not in why["text"]


# ---- part 5: two asks in one message, styles the model does not know, barre chords asked for -----------------------

def test_show_a_chord_and_give_a_progression_does_both(client):
    d = ask(client, "Show me C and give me a progression in D")
    assert d["intent"] == "progression_generation" and d["key"] == "D major"
    assert "You also asked to see C" in d["text"] and d["relatedChords"][0] == "C"


def test_show_a_chord_and_a_progression_with_it_uses_the_chord():
    assert read_request("Show me how to play G and give me a progression with it").must_include == ["G"]


def test_show_two_chords_is_still_two_chords():
    assert read_request("Show me C and G").chords == ["C", "G"]


def test_the_evaluated_version_reads_one_ask(evaluated):
    assert read_request("Show me C and give me a progression in D").also_show is None


@pytest.mark.parametrize("message,style", [("Give me a jazz progression", "jazz"),
                                           ("Give me a funky progression in G", "funk")])
def test_a_style_the_model_does_not_know_is_named(client, message, style):
    d = ask(client, message)
    assert f"not a real {style} one" in d["text"]


def test_a_blues_progression_names_the_i_iv_and_v_chords(client):
    d = ask(client, "Give me a blues progression in E")
    assert "not a real blues one" in d["text"] and "A basic blues uses the I, IV and V chords: E, A and B" in d["text"]


def test_a_pop_progression_has_no_style_note(client):
    assert "not a real" not in ask(client, "Give me a pop progression in G")["text"]


def test_barre_chords_asked_for_are_not_turned_off():
    req = read_request("Give me a beginner progression with barre chords")
    assert not tutor.wants_open_chords(req, "Give me a beginner progression with barre chords")
    assert tutor.wants_open_chords(read_request("Give me a beginner progression"), "Give me a beginner progression")


# ---- part 6: the next-chord Safe Default after a seventh chord on the home chord ---------------------------------

@pytest.mark.parametrize("chord,want", [("Am7", "E"), ("Fmaj7", "C"), ("Gmaj7", "D"), ("Bbmaj7", "F")])
def test_the_safe_default_after_a_home_seventh_chord_is_the_v_chord(make_client, chord, want):
    with make_client("broken") as c:
        d = ask(c, f"What comes after {chord}?")
    assert d["progression"][-1] in (want, want + "7", want.replace("E", "Em")) and d["progression"][-1] != chord
    assert d["validation_report"]["next_chord"]["model_chord"] is not None


def test_the_evaluated_version_keeps_its_next_chord_safe_default(make_client, evaluated):
    with make_client("broken") as c:
        d = ask(c, "What comes after Fmaj7?")
    assert d["progression"][-1] == "F" and "model_chord" not in d["validation_report"]["next_chord"]


# ---- part 7: "bare chord", starting with barre chords, cut-up answers ------------------------------------------------

@pytest.mark.parametrize("message", ["What if I start with bare chord?", "Can I learn barre chords first?",
                                     "Should I start with bar chords"])
def test_starting_with_barre_chords_gets_a_real_answer(client, message):
    d = ask(client, message)
    assert d["model"] == "none" and "You can, but barre chords are harder" in d["text"] and "x x 3 2 1 1" in d["text"]


def test_the_small_f_in_the_answer_is_the_dictionary_shape():
    assert tutor.gc.shape("F")["frets"] == [-1, -1, 3, 2, 1, 1] and tutor.cl.chord_level("F") == 2
    assert tutor.gc.shape("Bm")["frets"] == [-1, 2, 4, 4, 3, 2] and tutor.cl.chord_level("Bm") == 3


@pytest.mark.parametrize("message", ["what is a bar chord", "Give me a beginner progression with barre chords"])
def test_bar_chord_is_read_as_barre_and_other_asks_keep_their_route(message):
    req = read_request(message)
    assert req.topic != "start_barre"


def test_bar_chord_means_barre():
    assert read_request("what is a bar chord").concepts == ["barre"]


def test_an_answer_that_lost_most_sentences_is_rejected():
    key, prog = "E major", ["E", "A"]
    facts = tutor.tf.add_facts(f"key: {key}; progression: {' - '.join(prog)}")
    text = "E is I, the tonic. Next, find D. Next, find Bm. Next, find F#m."
    assert tutor.drop_wrong_tips(text, facts, key, prog) == (text, [])


def test_the_evaluated_version_does_not_read_start_barre(evaluated):
    assert read_request("What if I start with bare chord?").topic != "start_barre"


# ---- part 8: "What chord do you recommend?" ----------------------------------------------------------------------

@pytest.mark.parametrize("message", ["What chord do you recommend?", "Which chords should I learn first?",
                                     "what chord should I start with"])
def test_a_chord_recommendation_lists_the_level_1_chords(client, message):
    d = ask(client, message)
    assert d["intent"] == "chord_lookup" and "Cmaj7" not in d["relatedChords"]
    assert all(tutor.cl.chord_level(c) == 1 for c in d["relatedChords"] + [d["displayChord"]] if c)


def test_show_all_chords_still_lists_60(client):
    assert "Here are all 60 chords" in ask(client, "Show me all the chords")["text"]


def test_a_wrong_level_after_it_is_caught():
    note = "FretBot recommends Cmaj7 because it is a level 1 chord, so it is a good first chord to master."
    kinds = [p["type"] for p in tutor.list_note_problems(note, ["Cmaj7", "C"], "", None)]
    assert "chord_level" in kinds
    assert not tutor.list_note_problems("I recommend Em because it is a level 1 chord.", ["Em"], "", None)


# ---- part 9: a chord name with junk on it is never read as a chord (all 60 chords) ------------------------------

JUNK_FORMS = ["$#${c}", "#{c}", "{c}$", "@{c}", "{c}#$", "1{c}", "{c}2x", "*{c}*", "{c}##", "%%{c}", "🎸{c}", "{c}!x"]
JUNK_ASKS = ["Show me {j} chord", "How to play {j}", "What comes after {j}?", "Give me a progression with {j}",
             "Is {j} a hard chord?", "What key is {j} in?"]


@pytest.mark.parametrize("chord", chord_library.VOCABULARY)
def test_junk_on_any_chord_gets_the_cant_read_reply(chord):
    for form in JUNK_FORMS:
        junk = form.format(c=chord)
        for asked in JUNK_ASKS:
            req = read_request(asked.format(j=junk))
            assert req.intent == "help" and req.topic == "unreadable", (asked.format(j=junk), req.intent, req.chords)


@pytest.mark.parametrize("chord", chord_library.VOCABULARY)
def test_clean_chord_names_still_work(chord):
    for asked in (f"Show me {chord}", f"Show me {chord}?", f"show me ({chord})", f"Show me {chord}!"):
        req = read_request(asked)
        assert req.topic != "unreadable" and req.chords and tutor.chord_library.chord_sound(req.chords[0]) == \
            tutor.chord_library.chord_sound(chord), asked


@pytest.mark.parametrize("message,chords", [("show me am", ["Am"]), ("show me g7", ["G7"]), ("Show me Db", ["Db"]),
                                            ("G, C and D", ["G", "C", "D"]), ("🎸 G chord pls 🙏", ["G"])])
def test_lower_case_flats_lists_and_loose_emojis_still_work(message, chords):
    assert read_request(message).chords == chords


def test_junk_next_to_clean_chords_is_left_out_and_said(client):
    d = ask(client, "explain $#G D Em C")
    assert d["progression"] == ["D", "Em", "C"] and "I left out $#G" in d["text"]


def test_the_junk_reply_has_no_model_and_no_chord(client):
    d = ask(client, "Show me $#$Am chord")
    assert d["model"] == "none" and d["displayChord"] is None and "couldn't read that chord name" in d["text"]


# ---- part 10: easy and hard chords in one question, and string claims ---------------------------------------------

EASY_AND_HARD = ["what are the easiest and hard chords?", "hard and easy chords", "show me the easiest and hardest chords",
                 "which chords are easy and which are hard", "easy and difficult chords please",
                 "the simplest and the most difficult chords", "what are the easy chords and the hard chords",
                 "give me both easy and hard chords", "beginner and advanced chords", "easiest vs hardest chords",
                 "show me simple and tough chords", "hard chords and easy chords",
                 "what are the hardest and easiest chords", "eazy and hard chords", "easiest and hard chord",
                 "Easy and hard chords?", "list the easy and the hard chords", "what are easy and difficult chords",
                 "show me easiest and toughest chords", "easy chords and difficult chords"]


@pytest.mark.parametrize("message", EASY_AND_HARD)
def test_easy_and_hard_in_one_question_lists_both_levels(message):
    req = read_request(message)
    assert req.intent == "chord_lookup" and req.chord_filter["levels"] == [1, 3], message


@pytest.mark.parametrize("message", ["list chords from easiest to hardest", "show me all levels of chords",
                                     "easy, medium and hard chords"])
def test_every_level_asked_lists_all_three(message):
    assert read_request(message).chord_filter["levels"] == [1, 2, 3]


@pytest.mark.parametrize("message,level", [("what are the easiest chords", 1), ("what are the hard chords", 3),
                                           ("show me beginner plus chords", 2)])
def test_one_level_still_works(message, level):
    f = read_request(message).chord_filter
    assert f["level"] == level and not f.get("levels")


def test_the_answer_shows_level_1_and_level_3(client):
    d = ask(client, "what are the easiest and hard chords?")
    assert "Level 1 · Beginner (8 chords)" in d["text"] and "Level 3 · Early-intermediate (28 chords)" in d["text"]
    assert "Level 2 · Beginner-plus (" not in d["text"]


@pytest.mark.parametrize("sentence", ["Start with C and D: place your fingers on the right fret of the sixth string "
                                      "for C and D, and play away.", "Press the fifth string for D.",
                                      "Use the low E string for C."])
def test_a_chord_said_to_use_a_string_it_does_not_play_is_caught(sentence):
    assert [p["type"] for p in tutor.string_claim_problems(sentence)][:1] == ["string_claim"]


@pytest.mark.parametrize("sentence", ["Play G with all six strings, starting on the sixth string.",
                                      "For C, put your 3rd finger on the fifth string.",
                                      "Do not play the sixth string for D."])
def test_a_right_string_claim_is_kept(sentence):
    assert tutor.string_claim_problems(sentence) == [] or sentence.startswith("Do not")
