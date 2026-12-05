"""llamacpp mode (llamacpp_engine.py) against a small fake llama-server, so it runs without a GPU or llama.cpp.

The fake answers like llama-server: /health, /tokenize, and /completion with "content", "stop_type" and
"stopping_word". The tests check what the back end sends (the prompts and the settings) and that every route works.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

import app_pipeline as ap
import config
import llamacpp_engine as le
import settings
import theory_facts as tf
from conftest import ask


class FakeLlama(BaseHTTPRequestHandler):
    requests = []

    def log_message(self, *args):
        pass

    def _send(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send({"status": "ok"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/tokenize":
            return self._send({"tokens": list(range(len(body["content"]) // 4))})
        FakeLlama.requests.append(body)
        prompt = body["prompt"]
        if prompt.endswith('"progression":'):  # a chord list: the key's I V vi IV, stopped at "]"
            key = tf.KEY_RE.search(prompt).group(1)
            chords = ap.fallback_progression(key)
            return self._send({"content": " " + json.dumps(chords)[:-1], "stop_type": "word", "stopping_word": "]"})
        if prompt.endswith('"prediction": "'):  # a next chord
            return self._send({"content": 'C", "full', "stop_type": "limit"})
        key = tf.KEY_RE.search(prompt).group(1)  # an explanation: the rule engine's own, so it passes the checks
        prog = tf.extract_progression_chords(prompt.split("<|start_header_id|>user<|end_header_id|>")[1])
        return self._send({"content": ap.fallback_explanation(key, prog), "stop_type": "eos"})


@pytest.fixture
def fake_server():
    FakeLlama.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeLlama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()


@pytest.fixture
def llama_client(fake_server, tmp_path, monkeypatch):
    import app as server

    adapter = tmp_path / "adapter.gguf"
    adapter.write_bytes(b"not the real adapter")
    monkeypatch.setattr(settings, "MODEL_MODE", "llamacpp")
    monkeypatch.setattr(settings, "SESSION_DIR", tmp_path / "sessions")
    monkeypatch.setattr(server, "LIMIT", server.RateLimit(1000))
    monkeypatch.setattr(server, "load_engine",
                        lambda: le.LlamaCppModel("", "", str(adapter), fake_server, start_server=False))
    with TestClient(server.app) as c:
        yield c


def test_the_prompt_is_the_training_chat_layout():
    text = le.chat_text("SYS", "Q\n\nkey: C major", '{"a":')
    assert text == ("<|start_header_id|>system<|end_header_id|>\n\nCutting Knowledge Date: December 2023\n"
                    "Today Date: 26 Jul 2024\n\nSYS<|eot_id|><|start_header_id|>user<|end_header_id|>\n\n"
                    "Q\n\nkey: C major<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n\n{\"a\":")
    assert config.CHAT_TEMPLATE_KWARGS == {"date_string": "26 Jul 2024"}


def test_the_prefix_copies_match_inference_prefill():
    ip = pytest.importorskip("inference_prefill")  # needs transformers (the GPU requirements)
    q = "genre: rock; section: chorus; key: B minor; difficulty: beginner; progression_so_far: A G Bm C"
    assert le.next_chord_field_prefix(q) == ip.next_chord_field_prefix(q)
    assert le.close_field_answer("p", 'Em", "x') == ip.close_field_answer("p", 'Em", "x')
    assert le.FIELD_MAX_NEW_TOKENS == ip.FIELD_MAX_NEW_TOKENS


def test_health_says_llamacpp_and_checks_the_adapter_hash(llama_client):
    h = llama_client.get("/api/health").json()
    assert (h["model"], h["fine_tuned"], h["adapter_is_run3"]) == ("llamacpp", True, False)  # a fake adapter file
    assert len(h["adapter_sha256"]) == 64 and "llama.cpp" in h["device"]


def test_a_progression_uses_the_paper_settings(llama_client):
    d = ask(llama_client, "Give me a beginner chord progression in G major")
    assert d["model"] == "llamacpp" and d["status"] == "ok" and d["progression"] == ["G", "D", "Em", "C"]
    assert d["chord_level"]["level"] == 1
    prog, expl = FakeLlama.requests[0], FakeLlama.requests[1]
    assert prog["prompt"].endswith(ap.progression_prefix("G major")) and prog["stop"] == ["]"]
    assert (prog["n_predict"], prog["temperature"], prog["top_p"]) == (ap.PROG_MAX_NEW_TOKENS, 0.6, 0.9)
    assert config.SYSTEM_PROMPT in prog["prompt"]  # the chord list keeps the training prompt
    assert expl["grammar"] == le.NO_BRACE_GRAMMAR and expl["n_predict"] == settings.EXPLAIN_MAX_TOKENS
    assert "FretBot" in expl["prompt"]  # the explanation is the teacher's


def test_a_next_chord_is_greedy_and_short(llama_client):
    d = ask(llama_client, "What comes after G D Em?")
    assert d["intent"] == "next_chord" and d["progression"][-1] == "C" and d["model"] == "llamacpp"
    nxt = FakeLlama.requests[0]
    assert nxt["prompt"].endswith('"prediction": "') and nxt["temperature"] == 0.0 and nxt["n_predict"] == 12


def test_a_lookup_needs_no_model(evaluated, llama_client):
    d = ask(llama_client, "Show me Bm")
    assert d["model"] == "none" and FakeLlama.requests == [] and d["chord_shapes"]["Bm"]["level"] == 3


@pytest.mark.parametrize("listing,expected", [
    ("Available devices:\n  Vulkan0: AMD Radeon RX 6600 (8176 MiB, 7378 MiB free)", ("Vulkan", "AMD Radeon RX 6600")),
    ("Available devices:\n  CUDA0: NVIDIA GeForce RTX 3050 Laptop GPU (4095 MiB, 3300 MiB free)",
     ("CUDA", "NVIDIA GeForce RTX 3050 Laptop GPU")),
    ("no devices", None),
])
def test_the_gpu_name_is_read_from_the_vulkan_and_the_cuda_build(listing, expected):
    assert le.device_line(listing) == expected
