"""The model writes the music answers with FretBot's teacher personality; the JSON steps keep the training prompt; the
checker still reads every claim. Lookups, greetings and off-topic messages use no model (test_scope.py)."""

import pytest

from conftest import ask
from engine import TEACHER_PROMPT, MockModel

CONVERSATION = [  # (message, intent); the conversation that felt too strict, then the other request types
    ("What is an A minor", "concept"),
    ("I am a beginner in music, i do not know what you are talking about with these progression. Can you atleast "
     "explain to me simply what is an A minor? Plus i am intrigued with the beginner progression in A minor "
     "(Am – F – G – E7 – Am – F – G – E7 (i – VI – VII – V7 – i – VI – VII – V7). Can you explain to me what this is",
     "progression_explanation"),
    ('Can you explain to me what is the "own place relative to home?"', "concept"),
    ("Give me a progression in G major", "progression_generation"),
    ("What comes next?", "next_chord"),
    ("I know G, C and D", "learner_note"),
]


class Recorder(MockModel):
    """The mock model, recording which system prompt each call used."""
    calls = []

    def progression(self, question, prefix, context=""):
        self.calls.append(("progression", None, question["instruction"]))
        return super().progression(question, prefix, context)

    def explanation(self, question, context="", system=None, plain_text=False):
        assert plain_text == (system is not None)  # the teacher's replies are plain text, never JSON
        self.calls.append(("explanation", system, question["instruction"]))
        return super().explanation(question, context, system, plain_text)

    def next_chord(self, question, context=""):
        self.calls.append(("next_chord", None, question["instruction"]))
        return super().next_chord(question, context)


@pytest.fixture
def recorded(client):
    import app as server

    real, rec = server.STATE["engine"], Recorder()
    Recorder.calls = []
    server.STATE["engine"] = rec
    yield client, Recorder.calls
    server.STATE["engine"] = real


def test_music_questions_are_answered_by_the_model_as_the_teacher(recorded):
    client, calls = recorded
    sid = None
    for message, intent in CONVERSATION:
        start = len(calls)
        d = ask(client, message, sid)
        sid = d["session_id"]
        assert d["intent"] == intent, message
        assert d["model"] == "mock" and d["status"] == "ok", message  # the model, not a rule-written answer
        words = [c for c in calls[start:] if c[0] == "explanation"]
        assert words and all(system == TEACHER_PROMPT for _, system, _ in words), message
        assert any(message in instruction for _, _, instruction in words), message  # it answers what was asked
        assert d["validation_report"].get("final_errors", []) == [], message


def test_json_steps_keep_the_training_prompt(recorded):
    client, calls = recorded
    ask(client, "Give me a progression in G major")
    ask(client, "What comes after C G Am?")
    assert [c[1] for c in calls if c[0] in ("progression", "next_chord")] == [None, None]


def test_the_persona_stays_out_of_the_evaluated_code():
    import app_pipeline
    import inspect

    assert "TEACHER_PROMPT" not in inspect.getsource(app_pipeline)
    assert "guitar" in TEACHER_PROMPT and "outside what" in TEACHER_PROMPT


def test_a_minor_is_read_as_am_not_a(recorded):
    client, _ = recorded
    d = ask(client, "What is an A minor")
    assert d["displayChord"] == "Am" and d["key"] == "A minor"
    long = ask(client, CONVERSATION[1][0])
    assert "A" not in long["progression"] and long["progression"][:4] == ["Am", "F", "G", "E7"]
