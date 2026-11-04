"""Converts the preprocessed JSONL (instruction/input/output/...) records into
the prompt/completion chat format that SFTTrainer trains on. No training happens
here — this is purely the data-to-model-input bridge, and it's testable without
loading the full 3B model (only the tokenizer is needed).
"""

# PLAIN-ENGLISH GUIDE: turns one JSONL example into the chat the model trains on (paper l.260):
#   system:    "You are a music theory tutor for beginner acoustic guitar players..."
#   user:      instruction + input   e.g. "Predict the next chord ...  genre: pop; ... key: G major; progression_so_far: G C"
#   assistant: output                the correct answer the model learns to write
# The system and user messages are the "prompt", the assistant message is the "completion". The trainer uses
# Llama 3.2's own chat template to turn them into tokens, and it learns only from the completion
# (config.COMPLETION_ONLY_LOSS). The chat template always gets the same fixed date (config.CHAT_TEMPLATE_KWARGS).
# Changed 2026-10-09: before, every example was one block of text and the loss covered the whole text.

import json
import os

from transformers import AutoTokenizer

import config


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def record_to_messages(record):
    user_content = record["instruction"]
    if record.get("input"):
        user_content = f"{record['instruction']}\n\n{record['input']}"
    return [
        {"role": "system", "content": config.SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
        {"role": "assistant", "content": record["output"]},
    ]


def record_to_prompt_completion(record):
    """One training example: the prompt (system + user), the completion (assistant answer), and the fixed date.
    SFTTrainer reads the "chat_template_kwargs" column and passes it to the chat template."""
    messages = record_to_messages(record)
    return {"prompt": messages[:-1], "completion": messages[-1:],
            "chat_template_kwargs": dict(config.CHAT_TEMPLATE_KWARGS)}


def build_training_dataset(records):
    """A list of prompt/completion examples, ready for datasets.Dataset.from_list() and then SFTTrainer."""
    return [record_to_prompt_completion(r) for r in records]


def render_chat(messages, tokenizer, add_generation_prompt=False):
    """The chat as text, exactly as the model sees it (with the fixed date)."""
    return tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=add_generation_prompt,
                                         **config.CHAT_TEMPLATE_KWARGS)


def tokenize_for_training(record, tokenizer):
    """Tokens of one example and which of them the model learns from (1 = answer, 0 = prompt).
    This copies what SFTTrainer does with a prompt/completion example, so it can be checked without a GPU."""
    messages = record_to_messages(record)
    prompt_ids = tokenizer.apply_chat_template(messages[:-1], tokenize=True, return_dict=True,
                                               add_generation_prompt=True, **config.CHAT_TEMPLATE_KWARGS)["input_ids"]
    full_ids = tokenizer.apply_chat_template(messages, tokenize=True, return_dict=True,
                                             **config.CHAT_TEMPLATE_KWARGS)["input_ids"]
    if full_ids[:len(prompt_ids)] != prompt_ids:
        raise ValueError("the prompt tokens are not the start of the full example's tokens")
    return full_ids, [0] * len(prompt_ids) + [1] * (len(full_ids) - len(prompt_ids))


def load_stage_split(directory, prefix, split):
    path = os.path.join(directory, f"{prefix}_{split}.jsonl")
    return load_jsonl(path)


def main():
    print("Loading tokenizer (lightweight — no model weights)...")
    tokenizer = AutoTokenizer.from_pretrained(config.MODEL_ID)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    print(f"  vocab size: {tokenizer.vocab_size}")
    print(f"  chat template present: {tokenizer.chat_template is not None}")

    for label, directory, prefix in [("Stage 1 (Chordonomicon)", config.CHORDONOMICON_DIR, "chordonomicon"),
                                     ("Stage 2 (MF-Skills)", config.MFSKILLS_DIR, "mfskills")]:
        print(f"\nLoading a few {label} records...")
        for r in load_stage_split(directory, prefix, "train")[:3]:
            ids, mask = tokenize_for_training(r, tokenizer)
            print("--- rendered example ---")
            print(render_chat(record_to_messages(r), tokenizer))
            print(f"  ({len(ids)} tokens, {sum(mask)} of them are the answer the model learns from)")

    print("\nChecking max token length across a larger sample (Stage 1 train, first 2000)...")
    sample = load_stage_split(config.CHORDONOMICON_DIR, "chordonomicon", "train")[:2000]
    lengths = [len(tokenize_for_training(r, tokenizer)[0]) for r in sample]
    print(f"  max={max(lengths)}, mean={sum(lengths)/len(lengths):.1f}, "
          f"over MAX_SEQ_LENGTH({config.MAX_SEQ_LENGTH})={sum(1 for l in lengths if l > config.MAX_SEQ_LENGTH)}")


if __name__ == "__main__":
    main()
