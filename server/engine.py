"""The model behind the API: the fine-tuned model on an NVIDIA GPU ("real"), or a stand-in without a GPU ("mock").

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
#   RealModel   loads the 4-bit base model and the Run 3 adapter once; one GPU answer at a time (a lock)
#   MockModel   no model: writes a valid chord list of the key and the rule engine's explanation, so the
#               front end can be built and tested on any laptop. Answers say model="mock".
#   load_engine()  picks one of them from settings.MODEL_MODE
# =====================================================================================================

import hashlib
import json
import os
import random
import re
import threading
import zlib

import settings  # noqa: F401  (puts model_code/ on the import path first)

import app_pipeline as ap
import config
import inference_config as ic
import theory_facts as tf

# FretBot's personality: the system prompt of every reply the model writes in words on the live chat routes. It is not
# part of the paper's tests: the app test of Table 4.5 runs app_pipeline.model_writers with the training system prompt
# (config.SYSTEM_PROMPT), and the JSON steps here (the chord list, the next chord) keep that prompt too. The model's
# claims are still checked against the facts in the question.
TEACHER_PROMPT = (
    "You are FretBot, a friendly and patient guitar teacher for complete beginners. You only talk about acoustic guitar, "
    "chords and beginner music theory. If the learner asks about anything else, say politely that it is outside what "
    "you can help with and invite them to ask a guitar question. Talk to the learner directly and warmly, like a good "
    "teacher in a one-on-one lesson. First respond to what they said or asked. Use short sentences and everyday words, "
    "and explain any music word the first time you use it. Use only the chords and facts given in the question, and "
    "call a chord open or barre only when the facts say so. End with one encouraging tip or a next step.")
# Shorter answers (settings.SHORT_ANSWERS): one more line, so the model ends before the token limit.
SHORT_ANSWER_LINE = " Keep your answer short: about 4 to 6 sentences."
if settings.SHORT_ANSWERS:
    TEACHER_PROMPT += SHORT_ANSWER_LINE

# Version 2 (settings.V2, 2026-12-05): a professional chord-progression teacher who stays inside the study's topics.
# TEACHER_PROMPT above is kept unchanged for the evaluated version (CHORDLOGIC_V2=0). Note: the paper's app test
# (Table 4.5) used the training prompt for the explanation step, not either teacher prompt.
TEACHER_PROMPT_V2 = (
    "You are FretBot, a professional acoustic guitar teacher for complete beginners. You teach only beginner guitar "
    "chords and chord progressions: the chords of FretBot's beginner list, chord progressions, keys, Roman numerals, "
    "what each chord does in a key, open and barre chord shapes, and how to practise them. If the learner asks about "
    "anything else, say politely that it is outside what you teach and invite them to ask a chord question. Speak "
    "clearly and warmly, like a professional teacher in a one-on-one lesson. First answer what the learner asked, in "
    "short sentences and everyday words, and explain any music word the first time you use it. Use only the chords "
    "and facts given in the question, and call a chord open or barre only when the facts say so. Do not mention "
    "songs, artists or bands, do not make jokes, and do not add tips about anything other than chords and practice. "
    "End with one clear next step.")
if settings.SHORT_ANSWERS:
    TEACHER_PROMPT_V2 += SHORT_ANSWER_LINE


def teacher_prompt():
    """The teacher prompt of the running version: TEACHER_PROMPT_V2, or TEACHER_PROMPT for CHORDLOGIC_V2=0."""
    return TEACHER_PROMPT_V2 if settings.V2 else TEACHER_PROMPT

_SENTENCE_END = re.compile(r"[.!?][\"')\]]*(?=\s|$)")


def trim_to_sentence(text):
    """An answer that hit the token limit stops in the middle of a sentence: cut it back to its last full sentence.
    Text with no full sentence is kept as it is."""
    end = None
    for end in _SENTENCE_END.finditer(text):
        pass
    return text[:end.end()] if end else text


class RealModel:
    name = "real"

    def __init__(self, adapter_dir):
        import torch
        from peft import PeftModel

        from load_model import load_base_model

        if not os.path.isfile(os.path.join(adapter_dir or "", "adapter_config.json")):
            raise RuntimeError(f"CHORDLOGIC_ADAPTER_DIR has no adapter_config.json: {adapter_dir!r}")
        model, tokenizer = load_base_model()
        if model is None:
            raise RuntimeError("No CUDA GPU: the real model needs an NVIDIA GPU (use CHORDLOGIC_MODEL_MODE=mock).")
        self.model = PeftModel.from_pretrained(model, adapter_dir).eval()
        sha = adapter_sha256(adapter_dir)
        self.info = {"fine_tuned": True, "base_model": config.MODEL_ID,
                     "adapter": os.path.basename(adapter_dir.rstrip("/\\")), "adapter_sha256": sha,
                     "adapter_is_run3": sha == settings.RUN3_ADAPTER_SHA256, "device": torch.cuda.get_device_name(0)}
        self.tokenizer = tokenizer
        self.lock = threading.Lock()
        self.prog_gen = dict(ic.generation_kwargs("json", interactive=True), max_new_tokens=ap.PROG_MAX_NEW_TOKENS,
                             stop_strings=["]"], tokenizer=tokenizer)  # the same settings as app_pipeline.model_writers
        # the paper's explanation settings, with the app's token limit (512 in the paper, 300 for shorter answers)
        self.expl_gen = dict(ic.generation_kwargs("explanation", interactive=True),
                             max_new_tokens=settings.EXPLAIN_MAX_TOKENS)
        from inference_prefill import FIELD_MAX_NEW_TOKENS
        # the next-chord test's settings (next_chord_eval.model_answerer, prefill "fields"): greedy, chord only
        self.next_gen = dict(ic.generation_kwargs("json", interactive=False), max_new_tokens=FIELD_MAX_NEW_TOKENS)

    def _generate(self, question, gen, prefix="", context="", system=None, trim=False):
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
            new = out[0][input_ids.shape[1]:]
            text = self.tokenizer.decode(new, skip_special_tokens=True)
            if trim and len(new) >= gen["max_new_tokens"]:
                text = trim_to_sentence(text)
            return text

    def progression(self, question, prefix, context=""):
        return self._generate(question, self.prog_gen, prefix, context)

    def explanation(self, question, context="", system=None, plain_text=False, on_text=None, max_tokens=None):
        """plain_text: the model may not write a "{" (with the teacher prompt it otherwise wraps its answer in JSON).
        on_text (live drafts) is not used in real mode yet: the learner gets the checked answer only.
        max_tokens: a smaller limit for a short note (the chord list answer)."""
        gen = dict(self.expl_gen, max_new_tokens=max_tokens) if max_tokens else self.expl_gen
        if plain_text:
            if not hasattr(self, "_no_brace"):
                vocab = len(self.tokenizer)
                self._no_brace = [[i] for i in range(vocab) if "{" in self.tokenizer.decode([i])]
            gen = dict(gen, bad_words_ids=self._no_brace)
        return self._generate(question, gen, "", context, system, trim=settings.SHORT_ANSWERS)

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

    def explanation(self, question, context="", system=None, plain_text=False, on_text=None, max_tokens=None):
        self.last_system = system
        if question["input"].startswith("chord list:"):  # the short note of a chord list answer
            first = re.search(r"chords: ([^,;]+)", question["input"]).group(1)
            if self.kind == "broken":
                return f"These are fun chords. Start with Cmaj9 and {first}."
            text = (f"Great question! These chords build on each other. Start with {first} and switch to it slowly. "
                    "Play each string one at a time to check that it rings.")
            if on_text:
                on_text(text)
            return text
        if question["input"].startswith("chord question"):  # a general guitar question (tutor.do_chord_question)
            found = re.search(r"chords: ([^,;]+)", question["input"])
            first = found.group(1) if found and found.group(1) != "none" else ""
            if self.kind == "broken":
                return f"Try Cmaj9 first. {first} is easy."
            start = f"Start with {first} and switch to it slowly" if first else "Go slowly at first"
            text = (f"Good question! Practice a little every day and go slowly. {start}, then speed up when it "
                    "feels easy.")
            if on_text:
                on_text(text)
            return text
        key = tf.KEY_RE.search(question["input"]).group(1)
        prog = tf.extract_progression_chords(question["input"])
        if self.kind == "broken":
            text = f"In {key}, {(prog or ['C'])[0]} is the dominant and builds tension. Cmaj9 adds color."
        else:
            opener = "Great question! " if system else ""
            text = opener + ap.fallback_explanation(key, prog or tf.key_chord_names(key, tf.KEY_CHORDS)[:1])
        if on_text:  # a draft word by word, like a real model writing
            words = text.split(" ")
            for i in range(1, len(words) + 1):
                on_text(" ".join(words[:i]))
        return text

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
    if settings.MODEL_MODE == "llamacpp":  # the same adapter through llama.cpp, for an AMD GPU (llamacpp_engine.py)
        from llamacpp_engine import LlamaCppModel
        return LlamaCppModel(settings.LLAMA_DIR, settings.LLAMA_BASE_GGUF, settings.LLAMA_ADAPTER_GGUF, settings.LLAMA_PORT)
    if settings.MODEL_MODE != "mock":
        raise RuntimeError(f"CHORDLOGIC_MODEL_MODE must be 'mock', 'real' or 'llamacpp', not {settings.MODEL_MODE!r}")
    return MockModel(settings.MOCK_KIND)
