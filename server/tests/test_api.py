"""API tests (paper, Ch. III testing table: "POST /api/generate returns valid schema and status code 200 for valid
prompts"; schema tests; Safe Default)."""

import theory_facts as tf
from conftest import ask
from memory import valid_session_id


def test_health_says_mock_mode_is_not_the_fine_tuned_model(client):
    h = client.get("/api/health").json()
    assert (h["ok"], h["model"], h["model_ready"]) == (True, "mock", True)
    assert h["fine_tuned"] is False and h["adapter_is_run3"] is False and h["adapter_sha256"] is None


def test_adapter_hash_identifies_run3(tmp_path):
    import settings
    from engine import adapter_sha256

    (tmp_path / "adapter_model.safetensors").write_bytes(b"not the adapter")
    assert adapter_sha256(tmp_path) != settings.RUN3_ADAPTER_SHA256
    assert len(settings.RUN3_ADAPTER_SHA256) == 64


def test_first_message_gets_a_session_id(client):
    d = ask(client, "Give me a progression in G major")
    assert valid_session_id(d["session_id"])
    assert ask(client, "Explain it", d["session_id"])["session_id"] == d["session_id"]


def test_generation_passes_the_guardrail(client):
    d = ask(client, "Give me a progression in G major")
    assert d["intent"] == "progression_generation" and d["status"] == "ok" and d["model"] == "mock"
    assert d["key"] == "G major" and 3 <= len(d["progression"]) <= 8
    assert all(tf.in_key(c, "G major") for c in d["progression"])
    assert len(d["roman_numerals"]) == len(d["progression"])
    assert set(d["progression"]) <= set(d["chord_shapes"])
    assert d["validation_report"]["final_errors"] == [] and d["validation_report"]["schema_errors"] == []
    assert d["displayChord"] == d["progression"][0] and d["safe_default_triggered"] is False


def test_no_key_uses_an_easy_beginner_key(client):
    import tutor

    d = ask(client, "Show me a chord progression")
    assert d["key"] in tutor.DEFAULT_KEYS and d["validation_report"]["key_source"] == "default"
    assert "did not name a key" not in d["text"] and d["key"] in d["text"]


def test_safe_default_when_every_model_answer_fails(make_client):
    with make_client(mock_kind="broken") as c:
        d = ask(c, "Give me a progression in A minor")
        assert d["status"] == "safe_default" and d["safe_default_triggered"] is True
        assert d["progression"] == ["Am", "F", "C", "G"]  # i - VI - III - VII
        assert d["validation_report"]["final_errors"] == []
        assert d["retry_count"] == 4  # 3 progression tries + 3 explanation tries, minus the first of each
        e = ask(c, "Explain C G Am F")
        assert e["status"] == "safe_default" and e["validation_report"]["final_errors"] == []
        n = ask(c, "What comes after C G Am?")
        assert n["status"] == "safe_default" and n["progression"][-1] in ("C", "G")


def test_a_model_error_falls_back_instead_of_failing(client):
    import app as server

    class Failing:
        name = "real"

        def __getattr__(self, attr):
            def fail(*args):
                raise RuntimeError("CUDA out of memory")
            return fail

    real = server.STATE["engine"]
    server.STATE["engine"] = Failing()
    try:
        d = ask(client, "Give me a progression in D major")
    finally:
        server.STATE["engine"] = real
    assert d["status"] == "safe_default" and d["validation_report"]["model_error"] == "RuntimeError"
    assert d["progression"] == ["D", "A", "Bm", "G"]


def test_chord_lookup_shapes(evaluated, client):
    c = ask(client, "Show me a C chord")
    assert c["intent"] == "chord_lookup" and c["model"] == "none" and c["displayChord"] == "C"
    assert c["chord_shapes"]["C"]["frets"] == [-1, 3, 2, 0, 1, 0]
    f = ask(client, "How do I play F?")
    assert f["chord_shapes"]["F"]["barres"] == [{"fret": 1, "fromString": 4, "toString": 5, "finger": 1}]
    g = ask(client, "How do I play G major?")
    assert g["intent"] == "chord_lookup" and g["displayChord"] == "G"


def test_explanation_reads_the_key_from_the_chords(client):
    d = ask(client, "Explain C G Am F")
    assert d["intent"] == "progression_explanation" and d["key"] == "C major"
    assert d["validation_report"]["key_source"] == "inferred" and d["roman_numerals"] == ["I", "V", "vi", "IV"]
    assert d["validation_report"]["final_errors"] == []


def test_explanation_types(client):
    assert ask(client, "Explain C G Am F step by step")["validation_report"]["question_type"] == "steps"
    assert ask(client, "Why does Am F C G sound sad?")["validation_report"]["question_type"] == "why"
    numeral = ask(client, "What does V mean in D major?")
    assert numeral["validation_report"]["question_type"] == "numeral" and "A" in numeral["progression"]
    first = ask(client, "Give me a progression in G major")
    role = ask(client, f"What does {first['progression'][1]} do here?", first["session_id"])
    assert role["validation_report"]["question_type"] == "role" and role["progression"] == first["progression"]


def test_next_chord(client):
    d = ask(client, "What comes after C G Am?")
    assert d["intent"] == "next_chord" and d["status"] == "ok"
    assert d["progression"][:3] == ["C", "G", "Am"] and len(d["progression"]) == 4
    assert d["displayChord"] == d["progression"][-1]


def test_invalid_requests_get_400(client):
    for body in ({"user_prompt": ""}, {"user_prompt": "x" * 501}, {"user_prompt": "hi", "extra": 1},
                 {"user_prompt": "hi", "key": "H major"}, {"user_prompt": "hi", "session_id": "../../etc/passwd"},
                 {"user_prompt": "hi", "task_type": "delete_everything"}, {}):
        r = client.post("/api/generate", json=body)
        assert r.status_code == 400, body
    assert client.get("/api/session/not-a-uuid").status_code == 400


def test_rate_limit(make_client):
    with make_client(rate_limit=3) as c:
        codes = [c.post("/api/generate", json={"user_prompt": "Show me a C chord"}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_cors_allows_only_the_front_end(client):
    ok = client.options("/api/generate", headers={"Origin": "http://localhost:3000",
                                                  "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = client.options("/api/generate", headers={"Origin": "https://evil.example",
                                                   "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers


def test_unsupported_chord_gets_the_simple_chord(client):
    d = ask(client, "How do I play Cadd9?")
    assert d["intent"] == "help" and d["model"] == "none" and "Cadd9" in d["text"] and "Show me C" in d["text"]
