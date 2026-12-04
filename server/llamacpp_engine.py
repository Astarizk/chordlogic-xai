"""The fine-tuned model through llama.cpp ("llamacpp" mode): for a PC without an NVIDIA GPU, such as the team's AMD
RX 6600 desktop. Set CHORDLOGIC_MODEL_MODE=llamacpp (start_fretbot.cmd in the repository root does it).

What runs: llama.cpp's own server (llama-server.exe, Vulkan build, from ChordLogic-Local\\llama.cpp) with
  - the base model: Ollama's llama3.2:3b file (Llama 3.2 3B Instruct, 4-bit GGUF), and
  - the adapter: ChordLogic-Local\\adapters_gguf\\final_model\\adapter.gguf, the final adapter (2026-11-02, Run 3)
    turned into llama.cpp's format with ChordLogic-Local\\to_gguf.py. /api/health says adapter_is_run3 only when
    the file is exactly that conversion (settings.RUN3_GGUF_SHA256).
The back end starts that server by itself, talks to it over http://127.0.0.1:<port>, and stops it when it stops.

The model answers the same three calls as the real mode (engine.RealModel), with the same prompts:
  - the same chat layout as training: the training system prompt (or FretBot's teacher prompt), the fixed date
    "26 Jul 2024", the question, and the answer prefix the program writes (app_pipeline.progression_prefix);
  - the same settings: temperature 0.6 / top-p 0.9 for chord lists and explanations, greedy for the next chord,
    at most 64 tokens for a chord list (it stops at "]"), settings.EXPLAIN_MAX_TOKENS for an explanation (512 in
    the paper, 300 with shorter answers), 12 for a next chord;
  - "plain_text" (no "{" allowed) is done with a grammar instead of a list of banned tokens.
Every answer still goes through the same guardrail (rule engine, Music21, the chord dictionary, Pydantic).

Not the same as the paper's setup: the 4-bit base file is Ollama's (Q4_K_M), not bitsandbytes nf4, so answers can
differ a little from the Colab results. The paper's numbers were measured with the real mode only.
"""

import hashlib
import json
import logging
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request

import settings  # noqa: F401  (puts model_code/ on the import path first)

import app_pipeline as ap
import config
import inference_config as ic
from engine import trim_to_sentence

log = logging.getLogger("chordlogic")

# Copied from model_code/inference_prefill.py (that file imports transformers, which this mode does not install).
# tests/test_llamacpp.py checks that the two stay the same.
FIELD_MAX_NEW_TOKENS = 12


def next_chord_field_prefix(input_text):
    fields = {}
    for part in input_text.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            fields[k.strip()] = v.strip()
    known = {"task": "next_chord", "genre": fields["genre"], "section": fields["section"], "key": fields["key"],
             "progression_so_far": fields["progression_so_far"].split()}
    return json.dumps(known, ensure_ascii=False)[:-1] + ', "prediction": "'


def close_field_answer(prefix, generated):
    chord = generated.split('"', 1)[0].strip()
    return prefix + json.dumps(chord, ensure_ascii=False)[1:] + "}"


# A grammar that allows any text without "{" (the teacher's answers must be plain text, not JSON).
NO_BRACE_GRAMMAR = "root ::= [^{]*"


def chat_text(system, user, prefix=""):
    """Llama 3.2's chat layout with the fixed date (config.CHAT_TEMPLATE_KWARGS), up to the answer, plus the prefix.
    llama-server adds <|begin_of_text|> itself."""
    date = config.CHAT_TEMPLATE_KWARGS["date_string"]
    return ("<|start_header_id|>system<|end_header_id|>\n\n"
            f"Cutting Knowledge Date: December 2023\nToday Date: {date}\n\n{system}<|eot_id|>"
            f"<|start_header_id|>user<|end_header_id|>\n\n{user}<|eot_id|>"
            "<|start_header_id|>assistant<|end_header_id|>\n\n" + prefix)


def user_text(question):
    """The user message, as dataset_prep.record_to_messages builds it: instruction, a blank line, then the input."""
    return f"{question['instruction']}\n\n{question['input']}" if question.get("input") else question["instruction"]


_DEVICE_RE = re.compile(r"^\s*(Vulkan|CUDA|ROCm|SYCL|Metal)0: (.+?) \(", re.M)


def device_line(text):
    """(backend, GPU name) from llama-server --list-devices, or None: "CUDA0: NVIDIA GeForce RTX 3050 (4095 MiB, ...)"
    gives ("CUDA", "NVIDIA GeForce RTX 3050")."""
    m = _DEVICE_RE.search(text)
    return (m.group(1), m.group(2).strip()) if m else None


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class LlamaCppModel:
    name = "llamacpp"

    def __init__(self, llama_dir, base_gguf, adapter_gguf, port, start_server=True, timeout_s=300):
        self.url = f"http://127.0.0.1:{port}"
        self.lock = threading.Lock()
        self.process = None
        self.log_path = None
        self.exe = exe = os.path.join(llama_dir, "llama-server.exe" if os.name == "nt" else "llama-server")
        if start_server:
            for path, what in ((exe, "llama-server"), (base_gguf, "the base model (Ollama's llama3.2:3b file)"),
                               (adapter_gguf, "the adapter (adapter.gguf)")):
                if not os.path.isfile(path):
                    raise RuntimeError(f"Not found: {what}: {path!r}. See HOW_TO_RUN.md.")
            self.log_path = os.path.join(settings.SERVER_DIR, "data", "llama-server.log")
            os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
            log_file = open(self.log_path, "w", encoding="utf-8", errors="replace")
            # -ngl 99: every layer on the GPU. -c 4096: room for the question, the memory block and the answer
            # (on the RX 6600, -c 2048 wrote about 18% slower, so we keep 4096). -fa on: flash attention, which
            # reads the prompt about 20% faster. --no-webui: only the API. 127.0.0.1: other computers cannot
            # reach the model directly.
            self.process = subprocess.Popen(
                [exe, "-m", base_gguf, "--lora", adapter_gguf, "-ngl", "99", "-c", "4096", "-fa", "on",
                 "--host", "127.0.0.1", "--port", str(port), "--no-webui"],
                stdout=log_file, stderr=subprocess.STDOUT, cwd=llama_dir)
        self._wait_ready(timeout_s)
        if start_server:
            # A short first answer so the GPU is ready before the first learner asks something.
            try:
                self._complete(chat_text("You are FretBot.", "Hi"), {"max_new_tokens": 4})
            except (urllib.error.URLError, OSError, ValueError) as e:
                log.warning("llama.cpp warm-up answer failed (%s); the first answer may be slower", e)
        adapter_sha = sha256(adapter_gguf) if os.path.isfile(adapter_gguf) else None
        self.info = {"fine_tuned": True, "base_model": "Llama 3.2 3B Instruct, 4-bit GGUF (Ollama llama3.2:3b)",
                     "adapter": "adapter.gguf (final adapter 2026-11-02, Run 3, in llama.cpp format)",
                     "adapter_sha256": adapter_sha,
                     # true when the file is exactly Run 3's adapter converted by to_gguf.py (settings.RUN3_GGUF_SHA256)
                     "adapter_is_run3": adapter_sha == settings.RUN3_GGUF_SHA256,
                     "device": self._device_name()}

    # ---- the llama.cpp server ------------------------------------------------------------------------------

    def _wait_ready(self, timeout_s):
        """Waits until llama-server has loaded the model (GET /health answers 200)."""
        end = time.time() + timeout_s
        while time.time() < end:
            if self.process is not None and self.process.poll() is not None:
                raise RuntimeError(f"llama-server stopped (exit code {self.process.returncode}); see {self.log_path}")
            try:
                with urllib.request.urlopen(self.url + "/health", timeout=5) as r:
                    if r.status == 200:
                        return
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
                pass
            time.sleep(1)
        raise RuntimeError(f"llama-server did not get ready in {timeout_s} s; see {self.log_path}")

    def _device_name(self):
        """The GPU llama.cpp uses (llama-server --list-devices: "Vulkan0: AMD Radeon RX 6600 (8176 MiB, ...)", or
        "CUDA0: NVIDIA GeForce RTX 3050 ..." with the CUDA build), plus "(llama.cpp, Vulkan)" or "(llama.cpp, CUDA)"."""
        name, backend = None, "Vulkan"
        if os.path.isfile(self.exe):
            try:
                out = subprocess.run([self.exe, "--list-devices"], capture_output=True, text=True, timeout=30,
                                     encoding="utf-8", errors="replace")
                m = device_line(out.stdout + out.stderr)
                if m:
                    backend, name = m
            except (OSError, subprocess.SubprocessError):
                pass
        return f"{name or 'GPU'} (llama.cpp, {backend})"

    def _post(self, path, body, timeout=600):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def _complete(self, text, gen, stop=None, grammar=None, on_text=None, trim=False):
        """One answer from llama-server. gen: inference_config.generation_kwargs() (+ max_new_tokens).
        on_text: called with the text so far while the model writes (a draft for the learner).
        trim: if the answer hit the token limit, cut it back to its last full sentence."""
        body = {"prompt": text, "n_predict": gen["max_new_tokens"], "cache_prompt": True,
                "temperature": gen.get("temperature", 0.0) if gen.get("do_sample") else 0.0,
                "top_p": gen.get("top_p", 1.0) if gen.get("do_sample") else 1.0,
                "top_k": gen.get("top_k", 0) if gen.get("do_sample") else 0}
        if stop:
            body["stop"] = stop
        if grammar:
            body["grammar"] = grammar
        with self.lock:
            out = self._stream(body, on_text) if on_text else self._post("/completion", body)
        content = out.get("content", "")
        # llama-server leaves the stop word out; the transformers version keeps it (app_pipeline reads up to "]")
        if out.get("stop_type") == "word" and out.get("stopping_word"):
            content += out["stopping_word"]
        if trim and out.get("stop_type") == "limit":
            content = trim_to_sentence(content)
        return content

    def _stream(self, body, on_text):
        """The same answer as _post("/completion"), read piece by piece ("stream": true). Returns the last piece's
        fields (stop_type, stopping_word) with the whole text as "content"."""
        req = urllib.request.Request(self.url + "/completion", data=json.dumps(dict(body, stream=True)).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        text, last = "", {}
        with urllib.request.urlopen(req, timeout=600) as r:
            for line in r:
                line = line.decode("utf-8").strip()
                if not line.startswith("data:"):
                    continue
                last = json.loads(line[5:])
                if last.get("content"):
                    text += last["content"]
                    on_text(text)
                if last.get("stop"):
                    break
        return dict(last, content=text)

    def _system(self, system, context):
        base = config.SYSTEM_PROMPT if system is None else system
        return f"{base}\n\n{context}" if context else base

    # ---- the three calls (the same as engine.RealModel) --------------------------------------------------------

    def progression(self, question, prefix, context=""):
        gen = dict(ic.generation_kwargs("json", interactive=True), max_new_tokens=ap.PROG_MAX_NEW_TOKENS)
        return self._complete(chat_text(self._system(None, context), user_text(question), prefix), gen, stop=["]"])

    def explanation(self, question, context="", system=None, plain_text=False, on_text=None, max_tokens=None):
        # the paper's explanation settings, with the app's token limit (512 in the paper, 300 for shorter answers).
        # max_tokens: a smaller limit for a short note (the chord list answer).
        gen = dict(ic.generation_kwargs("explanation", interactive=True),
                   max_new_tokens=max_tokens or settings.EXPLAIN_MAX_TOKENS)
        return self._complete(chat_text(self._system(system, context), user_text(question)), gen,
                              grammar=NO_BRACE_GRAMMAR if plain_text else None, on_text=on_text,
                              trim=settings.SHORT_ANSWERS)

    def next_chord(self, question, context=""):
        prefix = next_chord_field_prefix(question["input"])
        gen = dict(ic.generation_kwargs("json", interactive=False), max_new_tokens=FIELD_MAX_NEW_TOKENS)
        answer = close_field_answer(prefix, self._complete(chat_text(self._system(None, context), user_text(question),
                                                                     prefix), gen))
        return json.loads(answer)["prediction"]

    def count_tokens(self, messages):
        """The model's own token count (llama-server /tokenize), or an estimate if that fails."""
        text = "".join(f"<|start_header_id|>{m['role']}<|end_header_id|>\n\n{m['content']}<|eot_id|>" for m in messages)
        try:
            return len(self._post("/tokenize", {"content": text, "add_special": True}, timeout=30)["tokens"])
        except Exception:  # noqa: BLE001  (memory compression only needs a close count)
            return sum(len(m["content"]) // 4 + 5 for m in messages)

    def close(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
