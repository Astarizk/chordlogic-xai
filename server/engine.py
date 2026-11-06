"""The model behind the API: the fine-tuned model ("real": 4-bit on an NVIDIA GPU, or unquantized on the CPU when
there is none), or a stand-in without a model ("mock").

Both answer one question at a time with the same three calls:
  progression(question, prefix, context)  the chord list the model writes after the program's JSON prefix
                                          (app_pipeline.progression_prefix); only the text after the prefix
  explanation(question, context, system, plain_text)
                                          the plain-text explanation of a progression whose facts are in the question;
                                          system = TEACHER_PROMPT for FretBot's replies, plain_text = no "{" allowed
  next_chord(question, context)           the chord the model writes after the next-chord JSON prefix
context is the "Relevant learner context" block from session memory ("" = none); it is added to the system prompt.
With no context the real model goes through next_chord_eval.generate_answers, the function behind the paper's tests.
count_tokens(messages) counts the tokens of a chat (the model's tokenizer, or an estimate in mock mode).
"""

# =====================================================================================================
# PLAIN-ENGLISH GUIDE
# -----------------------------------------------------------------------------------------------------
#   RealModel   loads the base model and the Run 3 adapter once; one answer at a time (a lock).
#               NVIDIA GPU: 4-bit, as in the paper. No NVIDIA GPU (or CHORDLOGIC_DEVICE=cpu): unquantized on the
#               CPU (bfloat16 by default, about 7 GB of memory), slower.
#   MockModel   no model: writes a valid chord list of the key and the rule engine's explanation, so the
#               front end can be built and tested on any laptop. Answers say model="mock".
#   load_engine()  picks one of them from settings.MODEL_MODE
# =====================================================================================================

import hashlib
import json
import os
import random
import threading
import zlib

import settings  # noqa: F401  (puts model_code/ on the import path first)

import app_pipeline as ap
import config
import inference_config as ic
import theory_facts as tf

# FretBot's personality (added 2026-11-06): the system prompt of every reply the model writes in words. The JSON
# steps (the chord list, the next chord) keep the training system prompt (config.SYSTEM_PROMPT), which the app test
# of Table 4.5 used. The model's claims are still checked against the facts in the question.
TEACHER_PROMPT = (
    "You are FretBot, a friendly and patient guitar teacher for complete beginners. Talk to the learner directly and "
    "warmly, like a good teacher in a one-on-one lesson. First respond to what they said or asked. Use short sentences "
    "and everyday words, and explain any music word the first time you use it. Use only the chords and facts given in "
    "the question. End with one encouraging tip or a next step.")


class RealModel:
    name = "real"

    def __init__(self, adapter_dir):
        import torch
        from peft import PeftModel

        from load_model import load_base_model, load_tokenizer
        from quantization_setup import cuda_available

        if not os.path.isfile(os.path.join(adapter_dir or "", "adapter_config.json")):
            raise RuntimeError(f"CHORDLOGIC_ADAPTER_DIR has no adapter_config.json: {adapter_dir!r}")
        if settings.DEVICE not in ("auto", "cuda", "cpu"):
            raise RuntimeError(f"CHORDLOGIC_DEVICE must be 'auto', 'cuda' or 'cpu', not {settings.DEVICE!r}")
        use_gpu = settings.DEVICE != "cpu" and cuda_available()
        if settings.DEVICE == "cuda" and not use_gpu:
            raise RuntimeError("CHORDLOGIC_DEVICE=cuda, but there is no CUDA GPU (NVIDIA driver and the CUDA build of "
                               "torch are needed). Use CHORDLOGIC_DEVICE=auto or cpu.")
        if use_gpu:
            # The setup of every result in the paper: the base in 4-bit NF4 on an NVIDIA GPU.
            model, tokenizer = load_base_model()
            device = torch.cuda.get_device_name(0)
        else:
            # CPU mode (no NVIDIA GPU, e.g. an AMD laptop): 4-bit NF4 needs CUDA, so the base is loaded unquantized.
            # The adapter is the same file, but the answers can differ slightly from the 4-bit setup of the paper,
            # and a reply takes about a minute or more.
            if settings.CPU_DTYPE not in ("bfloat16", "float32"):
                raise RuntimeError(f"CHORDLOGIC_CPU_DTYPE must be 'bfloat16' or 'float32', not {settings.CPU_DTYPE!r}")
            from transformers import AutoModelForCausalLM

            tokenizer = load_tokenizer()
            model = AutoModelForCausalLM.from_pretrained(config.MODEL_ID, dtype=getattr(torch, settings.CPU_DTYPE))
            device = f"CPU ({settings.CPU_DTYPE}, not 4-bit; slower than a GPU)"
        self.model = PeftModel.from_pretrained(model, adapter_dir).eval()
        sha = adapter_sha256(adapter_dir)
        self.info = {"fine_tuned": True, "base_model": config.MODEL_ID,
                     "adapter": os.path.basename(adapter_dir.rstrip("/\\")), "adapter_sha256": sha,
                     "adapter_is_run3": sha == settings.RUN3_ADAPTER_SHA256, "device": device}
        self.tokenizer = tokenizer
        self.lock = threading.Lock()
        self.prog_gen = dict(ic.generation_kwargs("json", interactive=True), max_new_tokens=ap.PROG_MAX_NEW_TOKENS,
                             stop_strings=["]"], tokenizer=tokenizer)  # the same settings as app_pipeline.model_writers
        self.expl_gen = ic.generation_kwargs("explanation", interactive=True)
        from inference_prefill import FIELD_MAX_NEW_TOKENS
        # the next-chord test's settings (next_chord_eval.model_answerer, prefill "fields"): greedy, chord only
        self.next_gen = dict(ic.generation_kwargs("json", interactive=False), max_new_tokens=FIELD_MAX_NEW_TOKENS)

    def _generate(self, question, gen, prefix="", context="", system=None):
        import torch

        from dataset_prep import record_to_messages
        from inference_prefill import prompt_ids
        from next_chord_eval import generate_answers

        with self.lock:
            if not context and system is None:
                return generate_answers(self.model, self.tokenizer, [question], gen, 1, [prefix],
                                        finish=lambda p, g: g)[0]
            messages = record_to_messages(question)[:-1]
            base = config.SYSTEM_PROMPT if system is None else system
            messages[0] = {"role": "system", "content": f"{base}\n\n{context}" if context else base}
            if prefix:
                ids = prompt_ids(messages, self.tokenizer, prefix)
            else:
                ids = self.tokenizer.apply_chat_template(messages, add_generation_prompt=True, return_tensors="pt",
                                                         return_dict=True, **config.CHAT_TEMPLATE_KWARGS)["input_ids"][0]
            input_ids = ids.unsqueeze(0).to(self.model.device)
            with torch.no_grad():
                out = self.model.generate(input_ids=input_ids, attention_mask=torch.ones_like(input_ids), **gen,
                                          use_cache=True, pad_token_id=self.tokenizer.pad_token_id)
            return self.tokenizer.decode(out[0][input_ids.shape[1]:], skip_special_tokens=True)

    def progression(self, question, prefix, context=""):
        return self._generate(question, self.prog_gen, prefix, context)

    def explanation(self, question, context="", system=None, plain_text=False):
        """plain_text: the model may not write a "{" (with the teacher prompt it otherwise wraps its answer in JSON)."""
        gen = self.expl_gen
        if plain_text:
            if not hasattr(self, "_no_brace"):
                vocab = len(self.tokenizer)
                self._no_brace = [[i] for i in range(vocab) if "{" in self.tokenizer.decode([i])]
            gen = dict(gen, bad_words_ids=self._no_brace)
        return self._generate(question, gen, "", context, system)

    def next_chord(self, question, context=""):
        from inference_prefill import close_field_answer, next_chord_field_prefix

        prefix = next_chord_field_prefix(question["input"])
        answer = close_field_answer(prefix, self._generate(question, self.next_gen, prefix, context))
        return json.loads(answer)["prediction"]

    def count_tokens(self, messages):
        ids = self.tokenizer.apply_chat_template(messages, tokenize=True, return_dict=True,
                                                 **config.CHAT_TEMPLATE_KWARGS)["input_ids"]
        return len(ids)


class MockModel:
    """No GPU. kind "good": a seeded 4-chord progression of the key's own chords, the rule engine's explanation and a
    simple next chord, so every answer passes the guardrail. kind "broken": a 24-chord loop and an explanation with a
    wrong claim, every time, so every retry and the Safe Default run (the same idea as app_pipeline.fake_writers)."""
    name = "mock"

    def __init__(self, kind="good"):
        self.kind = kind
        self.info = {"fine_tuned": False, "base_model": None, "adapter": None, "adapter_sha256": None,
                     "adapter_is_run3": False, "device": "none (mock mode: no model loaded)"}

    def progression(self, question, prefix, context=""):
        key = tf.KEY_RE.search(question["input"]).group(1)
        chords = tf.key_chord_names(key, tf.KEY_CHORDS)
        if self.kind == "broken":
            return " " + json.dumps([chords[0]] * 24)
        rng = random.Random(zlib.crc32((question["instruction"] + prefix).encode()) + len(context))
        prog = [chords[0]] + rng.sample(chords[1:], 3)
        return " " + json.dumps(prog) + ', "explanation": "..."}'

    def explanation(self, question, context="", system=None, plain_text=False):
        key = tf.KEY_RE.search(question["input"]).group(1)
        prog = tf.extract_progression_chords(question["input"])
        self.last_system = system
        if self.kind == "broken":
            return f"In {key}, {(prog or ['C'])[0]} is the dominant and builds tension. Cmaj9 adds color."
        opener = "Great question! " if system else ""
        return opener + ap.fallback_explanation(key, prog or tf.key_chord_names(key, tf.KEY_CHORDS)[:1])

    def next_chord(self, question, context=""):
        fields = {k.strip(): v.strip() for k, v in (p.split(":", 1) for p in question["input"].split(";") if ":" in p)}
        key, so_far = fields["key"], fields["progression_so_far"].split()
        if self.kind == "broken":
            return "H#sus13"
        chords = tf.key_chord_names(key, tf.KEY_CHORDS)
        tonic, dominant = chords[0], next(c for c in chords if tf.chord_numeral(c, key, seventh=False) in ("V", "v"))
        return dominant if so_far[-1] == tonic else tonic

    def count_tokens(self, messages):
        """An estimate (about 4 characters per token, plus the chat template's few tokens per message)."""
        return sum(len(m["content"]) // 4 + 5 for m in messages)


def adapter_sha256(adapter_dir):
    h = hashlib.sha256()
    with open(os.path.join(adapter_dir, "adapter_model.safetensors"), "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load_engine():
    if settings.MODEL_MODE == "real":
        return RealModel(settings.ADAPTER_DIR)
    if settings.MODEL_MODE != "mock":
        raise RuntimeError(f"CHORDLOGIC_MODEL_MODE must be 'mock' or 'real', not {settings.MODEL_MODE!r}")
    return MockModel(settings.MOCK_KIND)
