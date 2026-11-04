"""Session memory tests (paper, Ch. III testing table: "session_id is created; memory JSONL is written; retrieved
memory matches same session; session memory is not inserted for another session_id"; Table 4.6 measures)."""

import json

import pytest

from conftest import ask
from memory import SessionMemory, learner_statements, new_session_id, summarize_session_context

FIELDS = {"session_id", "memory_id", "timestamp_utc", "memory_type", "content", "source_turns", "importance_score",
          "expires_after_session"}


def test_statements_become_records():
    kinds = [k for k, _, _ in learner_statements("I'm a beginner. I know G, C and D, I like country, "
                                                 "and I can't play barre chords. I want to learn strumming.")]
    assert kinds == ["known_chords", "correction", "preferred_genre", "learner_profile", "current_goal"]
    assert learner_statements("Give me a progression in G") == []


def test_memory_jsonl_written_with_the_paper_fields(client, tmp_path):
    d = ask(client, "I know G, C, D and Em")
    assert d["intent"] == "learner_note" and "The learner knows G, C, D and Em." in d["text"]
    path = tmp_path / "sessions" / f"{d['session_id']}.jsonl"
    rec = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert set(rec) == FIELDS and rec["memory_type"] == "known_chords" and rec["session_id"] == d["session_id"]


def test_memory_is_used_in_the_same_session_only(client):
    a = ask(client, "I like country music and I know G, C and D")
    a2 = ask(client, "Give me a progression in G major", a["session_id"])
    assert a2["memory_used"] is True
    b = ask(client, "Give me a progression in G major")  # a new session
    assert b["session_id"] != a["session_id"] and b["memory_used"] is False
    assert client.get(f"/api/session/{b['session_id']}").json()["records"] == []
    records = client.get(f"/api/session/{a['session_id']}").json()["records"]
    assert records and all(r["session_id"] == a["session_id"] for r in records)


def test_preferred_genre_fills_the_next_chord_question(client):
    a = ask(client, "I mostly play rock")
    n = ask(client, "What comes after G C D?", a["session_id"])
    assert n["validation_report"]["next_chord"]["genre"] == "rock" and n["memory_used"] is True


def test_a_foreign_record_in_the_file_is_never_returned(tmp_path):
    mem = SessionMemory(tmp_path, 1024, lambda m: 0)
    a, b = new_session_id(), new_session_id()
    mem.remember(a, "known_chords", "The learner knows G.", [1], 0.9)
    with open(tmp_path / f"{a}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"session_id": b, "memory_id": "x", "memory_type": "known_chords",
                            "content": "The learner knows F.", "importance_score": 0.9,
                            "timestamp_utc": "", "source_turns": [], "expires_after_session": True}) + "\n")
    assert [r["content"] for r in mem.load_session_memory(a)] == ["The learner knows G."]
    assert mem.retrieve(b, "F") == []


def test_invalid_session_ids_never_touch_the_disk(tmp_path):
    mem = SessionMemory(tmp_path, 1024, lambda m: 0)
    for bad in ("../x", "abc", "", "00000000-0000-1000-8000-000000000000"):
        with pytest.raises(ValueError):
            mem.load_session_memory(bad)


def test_compression_at_75_percent_of_the_prompt_budget(tmp_path):
    mem = SessionMemory(tmp_path, 100, lambda msgs: 10 * len(msgs))  # threshold 75 tokens = 8 messages
    assert mem.threshold == 75
    sid = new_session_id()
    for i in range(3):
        mem.add_turn(sid, "user", f"Give me a progression in G major ({i})")
        mem.add_turn(sid, "assistant", "...", answer={"key": "G major", "progression": ["G", "C", "D"]})
        assert mem.compress_if_needed(sid) == []
    mem.add_turn(sid, "user", "one more")  # 7 messages = 70 tokens: still under the threshold
    assert mem.compress_if_needed(sid) == []
    mem.add_turn(sid, "assistant", "...")  # 80 tokens
    new = mem.compress_if_needed(sid)
    assert {r["memory_type"] for r in new} == {"prior_progression", "current_goal"}
    assert len(mem.state(sid)["turns"]) == 4


def test_retrieval_ranks_and_formats_the_context(tmp_path):
    mem = SessionMemory(tmp_path, 1024, lambda m: 0)
    sid = new_session_id()
    mem.remember(sid, "prior_progression", "Earlier the learner worked on G - C - D in G major.", [2], 0.6)
    mem.remember(sid, "known_chords", "The learner knows G, C and D.", [1], 0.9)
    mem.remember(sid, "preferred_genre", "The learner prefers pop music.", [1], 0.8)
    mem.remember(sid, "preferred_genre", "The learner prefers country music.", [5], 0.8)
    got = [r["content"] for r in mem.retrieve(sid, "What chords can I play in E minor?")]
    assert got == ["The learner knows G, C and D.", "The learner prefers country music."]
    assert "Earlier the learner worked on G - C - D in G major." in \
        [r["content"] for r in mem.retrieve(sid, "explain the G C D progression again")]
    block = SessionMemory.context_block(mem.retrieve(sid, "hello"))
    assert block.startswith("Relevant learner context") and "The learner knows G, C and D." in block


def test_delete_session(client):
    a = ask(client, "I know G and C")
    assert client.delete(f"/api/session/{a['session_id']}").json()["deleted"] is True
    assert client.get(f"/api/session/{a['session_id']}").json()["records"] == []
    assert client.delete(f"/api/session/{a['session_id']}").json()["deleted"] is False


def test_summary_of_turns():
    turns = [{"role": "assistant", "content": "", "turn": 2, "answer": {"key": "D major", "progression": ["D", "G"]}},
             {"role": "user", "content": "hi", "turn": 3, "answer": None}]
    kinds = [r[0] for r in summarize_session_context(turns)]
    assert kinds == ["prior_progression", "current_goal"]
