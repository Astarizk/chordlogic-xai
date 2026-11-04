"""Model loading + LoRA attachment, in the order the paper's quantization table
prescribes: load the base model in 4-bit -> prepare_model_for_kbit_training()
-> inject LoRA (Stage 1) or load the Stage 1 adapter as trainable (Stage 2).

Run directly (`python load_model.py`) to load the real model, attach a fresh
LoRA adapter, and run ONE forward pass (no backward, no optimizer) as a sanity
check. On a CPU-only machine (the original laptop: no CUDA, ~7.9GB RAM) it
skips the load so it can't OOM/hang the machine; --force-cpu-load overrides.
"""

# =====================================================================================================
# PLAIN-ENGLISH GUIDE - loading the model for training, in the paper's order
# -----------------------------------------------------------------------------------------------------
#  1. load_base_model(): load Llama-3.2-3B-Instruct in 4-bit onto the GPU, plus its tokenizer (the part
#     that turns text into numbers). The first time, it downloads ~6 GB from Hugging Face (needs HF_TOKEN).
#  2. prepare_base_for_training(): freeze all original weights and switch on "gradient checkpointing"
#     (saves GPU memory by recomputing some values instead of storing them). This is the paper's
#     prepare_model_for_kbit_training(). --lean-kbit-prep does the same WITHOUT converting the big word
#     table to 32-bit - only needed on 4 GB GPUs (a disclosed deviation).
#  3. attach_new_lora()  (Stage 1): add fresh LoRA add-ons - the only part that will be trained.
#     attach_adapter()   (Stage 2): load the best Stage 1 add-ons and keep training them.
#  python training/load_model.py = load the model and make one test prediction (no training).
# =====================================================================================================

import argparse
import os
import sys

import torch
from peft import PeftModel, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer

import config
from dataset_prep import load_jsonl, record_to_messages
from lora_setup import apply_lora
from quantization_setup import build_bnb_config, cuda_available


def load_tokenizer():
    tokenizer = AutoTokenizer.from_pretrained(config.MODEL_ID)
    if tokenizer.pad_token is None:
        # Llama-3.2 ships without a pad token. Reusing <|eot_id|> is safe with
        # TRL 1.x: padding positions are masked via the attention mask, and the
        # real end-of-turn token keeps its label (verified empirically).
        tokenizer.pad_token = tokenizer.eos_token
    return tokenizer


def load_base_model(force_cpu_load=False):
    """Returns (model, tokenizer), or (None, None) if there is no GPU and
    force_cpu_load is False (skip rather than risk an OOM)."""
    has_cuda = cuda_available()
    print(f"CUDA available: {has_cuda}")

    if not has_cuda and not force_cpu_load:
        print(
            "\nSkipping the real model load: no CUDA GPU on this machine. "
            "bitsandbytes 4-bit quantization requires CUDA, and a 3B-parameter "
            "model won't fit in a small-RAM CPU box. Run this on the GPU machine, "
            "or pass --force-cpu-load for a slow full-precision CPU load."
        )
        return None, None

    tokenizer = load_tokenizer()
    if has_cuda:
        print(f"Loading {config.MODEL_ID} in 4-bit (nf4, double quant, float16 compute)...")
        model = AutoModelForCausalLM.from_pretrained(
            config.MODEL_ID,
            quantization_config=build_bnb_config(),
            device_map=config.DEVICE_MAP,
            dtype=torch.float16,   # non-quantized modules (embedding, norms) in fp16: matches fp16 training, and a GTX 1650 has no bf16
        )
    else:
        print("WARNING: --force-cpu-load: loading full-precision on CPU (slow; structural check only).")
        model = AutoModelForCausalLM.from_pretrained(config.MODEL_ID, dtype=torch.float32)
    return model, tokenizer


def prepare_base_for_training(model):
    """Paper quantization table: gradient_checkpointing=True and
    prepare_model_for_kbit_training() "Applied before LoRA injection"."""
    if not config.APPLY_PREPARE_MODEL_FOR_KBIT_TRAINING:
        return model
    if config.KBIT_PREP_UPCAST_TO_FP32:
        return prepare_model_for_kbit_training(
            model,
            use_gradient_checkpointing=config.GRADIENT_CHECKPOINTING,
            gradient_checkpointing_kwargs={"use_reentrant": False},
        )
    # DEVIATION for small-VRAM GPUs (see config.KBIT_PREP_UPCAST_TO_FP32): the same
    # preparation steps peft performs, minus the fp32 up-cast of every fp16/bf16 parameter.
    for param in model.parameters():
        param.requires_grad = False
    if config.GRADIENT_CHECKPOINTING:
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        if hasattr(model, "enable_input_require_grads"):
            model.enable_input_require_grads()
    return model


def attach_new_lora(model):
    """Stage 1: fresh LoRA adapter on the (prepared) base model."""
    return apply_lora(prepare_base_for_training(model))


def attach_adapter(model, adapter_dir):
    """Stage 2: continue training the Stage 1 adapter (paper: "The Stage 1
    adapter is loaded using PeftModel.from_pretrained()")."""
    model = prepare_base_for_training(model)
    model = PeftModel.from_pretrained(model, adapter_dir, is_trainable=True)
    model.print_trainable_parameters()
    return model


def sanity_forward_pass(model, tokenizer):
    print("\nRunning one forward pass (no backward, no optimizer — not training)...")
    sample = load_jsonl(os.path.join(config.CHORDONOMICON_DIR, "chordonomicon_train.jsonl"))[0]
    text = tokenizer.apply_chat_template(record_to_messages(sample), tokenize=False, **config.CHAT_TEMPLATE_KWARGS)
    inputs = tokenizer(text, return_tensors="pt", truncation=True, max_length=config.MAX_SEQ_LENGTH,
                       add_special_tokens=False)
    if next(model.parameters()).is_cuda:
        inputs = {k: v.to(model.device) for k, v in inputs.items()}
    model.eval()
    with torch.no_grad():
        outputs = model(**inputs, labels=inputs["input_ids"])
    print(f"  forward pass OK. loss={outputs.loss.item():.4f}, logits shape={tuple(outputs.logits.shape)}")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--force-cpu-load", action="store_true")
    parser.add_argument("--lean-kbit-prep", action="store_true",
                        help="deviation for small-VRAM GPUs: skip prepare_model_for_kbit_training's fp32 up-cast")
    args = parser.parse_args(argv)
    if args.lean_kbit_prep:
        config.KBIT_PREP_UPCAST_TO_FP32 = False

    model, tokenizer = load_base_model(force_cpu_load=args.force_cpu_load)
    if model is None:
        return 0
    model = attach_new_lora(model)
    sanity_forward_pass(model, tokenizer)
    print("\nModel + kbit-prep + LoRA + forward pass verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
