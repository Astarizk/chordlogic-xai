"""Shorter answers (the 300-token limit, the sentence trim, the prompt line) and POST /api/generate/stream."""

import json

import settings
from conftest import ask
from engine import SHORT_ANSWER_LINE, TEACHER_PROMPT, trim_to_sentence


def stream(client, prompt, session_id=None):
    body = {"user_prompt": prompt, **({"session_id": session_id} if session_id else {})}
    r = client.post("/api/generate/stream", json=body)
    assert r.status_code == 200, r.text
    return [json.loads(line) for line in r.text.splitlines() if line.strip()]


def test_a_cut_answer_goes_back_to_its_last_full_sentence():
    assert trim_to_sentence("G is home. D pulls back to G. Em is the sad") == "G is home. D pulls back to G."
    assert trim_to_sentence('Try "G - D - Em - C!" Then play it slowly and') == 'Try "G - D - Em - C!"'
    assert trim_to_sentence("Nice work. Keep going!") == "Nice work. Keep going!"
    assert trim_to_sentence("no full sentence here") == "no full sentence here"


def test_short_answers_are_the_default():
    assert settings.SHORT_ANSWERS and settings.EXPLAIN_MAX_TOKENS == 300
    assert TEACHER_PROMPT.endswith(SHORT_ANSWER_LINE)


def test_the_stream_ends_with_the_same_checked_answer(client):
    events = stream(client, "Explain G D Em C in G major")
    drafts = [e for e in events if e["type"] == "draft"]
    final = events[-1]
    assert events[-1]["type"] == "final" and [e["type"] for e in events].count("final") == 1
    assert drafts and len(drafts[-1]["text"]) >= len(drafts[0]["text"])  # the draft grows word by word
    answer = final["answer"]
    assert answer["status"] == "ok" and answer["intent"] == "progression_explanation"
    assert answer["validation_report"]["final_errors"] == []
    assert answer["explanation"] in answer["text"]
    # the same fields as /api/generate (a second session, so memory does not change the answer)
    plain = ask(client, "Explain G D Em C in G major")
    assert set(answer) == set(plain) and answer["progression"] == plain["progression"]


def test_a_rejected_draft_is_replaced_by_the_safe_default(make_client):
    with make_client(mock_kind="broken") as c:
        events = stream(c, "Explain G D Em C in G major")
    types = [e["type"] for e in events]
    assert types[0] == "draft" and "retry" in types and types[-1] == "final"
    answer = events[-1]["answer"]
    assert answer["status"] == "safe_default" and answer["safe_default_triggered"] is True
    draft = events[types.index("retry") - 1]["text"]  # the whole first try
    assert "Cmaj9" in draft and "Cmaj9" not in answer["explanation"]  # the rejected draft never reaches the answer


def test_no_model_call_means_no_draft(evaluated, client):
    events = stream(client, "Show me Bm")
    assert [e["type"] for e in events] == ["final"] and events[0]["answer"]["model"] == "none"


def test_drafts_can_be_switched_off(client, monkeypatch):
    monkeypatch.setattr(settings, "STREAM_DRAFTS", False)
    events = stream(client, "Explain G D Em C in G major")
    assert [e["type"] for e in events] == ["final"]


def test_the_stream_checks_the_request_first(client):
    r = client.post("/api/generate/stream", json={"user_prompt": "hi", "session_id": "../bad"})
    assert r.status_code == 400
