"""Training configuration — a literal transcription of the thesis's Chapter III
tables ("Sequential Fine-tuning framework"). Every value below is annotated
with the paper table it comes from; anything the paper does NOT specify is
marked "NOT IN PAPER" so it's obvious which choices are ours. Nothing here
trains a model.

Paper tables transcribed here:
  - Quantization table          (load_in_4bit, nf4, double quant, float16 compute,
                                 device_map auto, gradient_checkpointing,
                                 prepare_model_for_kbit_training before LoRA)
  - LoRA Parameter table
  - Stage 1 Training Parameter table
  - Stage 2 Training Parameter table
  - Checkpoint Outputs table    (adapter/merged/tokenizer directories)
"""

# =====================================================================================================
# PLAIN-ENGLISH GUIDE - the settings file for training
# -----------------------------------------------------------------------------------------------------
# Every number training uses lives here, copied from the paper's tables (checked by verify_setup.py).
#   - MODEL_ID: the model we fine-tune - Llama 3.2 3B Instruct (3 billion parameters).
#   - Quantization ("4-bit"): the model's weights are stored in 4 bits instead of 16, so it fits on a
#     normal GPU; the math itself is done in float16.
#   - LoRA: the original 3B weights stay FROZEN. Small add-on matrices (size r=16) are attached to 7 kinds
#     of layers and only they are trained: 24.3 million numbers = 0.75% of the model. The trained add-ons
#     are the "adapter" - that is the result of training.
#   - Training settings (per stage): 1 example at a time, 8 added up before each update (= 8 examples per
#     step); learning rate = how big each update is (2e-4 in Stage 1, a much smaller 1e-5 in Stage 2 so it
#     does not forget Stage 1); cosine schedule = the rate slowly shrinks; the validation loss is checked
#     and a checkpoint saved every 100 steps, and the best checkpoint is kept.
#   - Output folders: outputs/chordonomicon_lora_best (after Stage 1), outputs/chordlogic_final_lora_best (final).
# Anything marked "NOT IN PAPER" is our own choice, explained right next to it.
# =====================================================================================================

import json
import os

# Default layout = the project/ folder. In the shared "ChordLogic DataPrePro & Model" folder a layout.json
# next to this file points to the datasets and the outputs folder there (paths relative to this file), so
# the same code runs from any location. Without layout.json nothing changes.
_HERE = os.path.dirname(os.path.abspath(__file__))
_LAYOUT = {}
if os.path.exists(os.path.join(_HERE, "layout.json")):
    with open(os.path.join(_HERE, "layout.json"), encoding="utf-8-sig") as _f:   # -sig: accepts Notepad's BOM too
        _LAYOUT = json.load(_f)


def _path(key, default):
    return os.path.normpath(os.path.join(_HERE, _LAYOUT[key])) if key in _LAYOUT else default


PROJECT_ROOT = os.path.dirname(_HERE)
DATA_PROCESSED = os.path.join(PROJECT_ROOT, "data", "processed")
CHORDONOMICON_DIR = _path("chordonomicon_dir", os.path.join(DATA_PROCESSED, "chordonomicon"))
MFSKILLS_DIR = _path("mfskills_dir", os.path.join(DATA_PROCESSED, "mfskills"))

# --- Base model (paper: Checkpoint Outputs table, "Base model") ---
# The env override exists ONLY as an escape hatch for a GPU too small for the
# 3B model (the target machine is a 4GB GTX 1650). Using anything other than
# the paper's model (e.g. meta-llama/Llama-3.2-1B-Instruct) is a deviation from
# the thesis and needs the user's explicit approval.
MODEL_ID = os.environ.get("CHORDLOGIC_MODEL_ID", "meta-llama/Llama-3.2-3B-Instruct")
# Paper: "or, if the panel requires base-model adaptation instead of
# instruction-tuned adaptation, meta-llama/Llama-3.2-3B."
MODEL_ID_BASE_FALLBACK = "meta-llama/Llama-3.2-3B"

SEED = 42                # paper: seed 42 (both stages)
MAX_SEQ_LENGTH = 1024    # paper: "1024 tokens; reduce to 768 if OOM occurs"
MAX_SEQ_LENGTH_OOM_FALLBACK = 768

# NOT IN PAPER: the chat-format system prompt (the paper says only that "a chat
# template ... places the instruction and optional input in the user message and
# the target answer in the assistant message").
SYSTEM_PROMPT = (
    "You are a music theory tutor for beginner acoustic guitar players. "
    "Explain chords, keys, and progressions in simple, encouraging language."
)

# NOT IN PAPER (added 2026-10-09): Llama 3.2's chat template writes "Today Date: <today>" into every prompt.
# Without a fixed date the training text would change with the day it was built, and the tests and the web app
# would show the model a different date than it was trained with. "26 Jul 2024" is the template's own fallback
# date. Every place that builds a prompt (training, evaluation, the web app) must pass these same settings.
CHAT_TEMPLATE_KWARGS = {"date_string": "26 Jul 2024"}

# NOT IN PAPER (approved 2026-10-09): the model learns only from the answer (the assistant message). The system
# prompt and the question are still read by the model, but they are not part of the loss, so it does not spend
# its training on repeating the same system prompt in every example.
COMPLETION_ONLY_LOSS = True

# --- Quantization table ---
BNB_LOAD_IN_4BIT = True
BNB_4BIT_QUANT_TYPE = "nf4"
BNB_4BIT_USE_DOUBLE_QUANT = True
BNB_4BIT_COMPUTE_DTYPE = "float16"          # paper: torch.float16 (NOT bfloat16)
DEVICE_MAP = "auto"
GRADIENT_CHECKPOINTING = True
APPLY_PREPARE_MODEL_FOR_KBIT_TRAINING = True  # "Applied before LoRA injection"
# NOT IN PAPER — small-VRAM escape hatch (see CONTINUATION_HANDOFF.md §8.3).
# True  = the paper-literal peft.prepare_model_for_kbit_training(), which casts EVERY fp16/bf16
#         parameter to fp32 — including the tied 128k-vocab embedding/lm_head (394M params):
#         ~0.73 GiB -> ~1.47 GiB, plus a transient fp16 autocast copy. Computed peak on the real
#         architecture ~4.7 GiB: expected NOT to fit a 4 GB GTX 1650.
# False = a lean equivalent (freeze base, gradient checkpointing, input grads) WITHOUT the fp32
#         up-cast: ~3.2 GiB. A deviation from the literal API call, not from the recipe's purpose;
#         tell the user if you use it. CLI: --lean-kbit-prep on the training scripts.
KBIT_PREP_UPCAST_TO_FP32 = True

# --- LoRA Parameter table ---
LORA_R = 16
LORA_ALPHA = 32
LORA_DROPOUT = 0.05
LORA_BIAS = "none"
LORA_TASK_TYPE = "CAUSAL_LM"
LORA_TARGET_MODULES = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]

# --- Checkpoint Outputs table (paths relative to the project root) ---
OUTPUTS_DIR = _path("outputs_dir", os.path.join(PROJECT_ROOT, "outputs"))
STAGE1_BEST_DIR = os.path.join(OUTPUTS_DIR, "chordonomicon_lora_best")        # "Stage 1 adapter"
STAGE2_BEST_DIR = os.path.join(OUTPUTS_DIR, "chordlogic_final_lora_best")     # "Stage 2 adapter"
MERGED_DIR = os.path.join(OUTPUTS_DIR, "chordlogic_merged")                   # "Merged optional model"
TOKENIZER_DIR = os.path.join(STAGE2_BEST_DIR, "tokenizer")                    # "Tokenizer"
# NOT IN PAPER: working dirs where the Trainer writes its rolling checkpoint-N
# folders (save_total_limit=3); the *_BEST_DIR above receive the best adapter.
STAGE1_RUN_DIR = os.path.join(OUTPUTS_DIR, "runs", "stage1_chordonomicon")
STAGE2_RUN_DIR = os.path.join(OUTPUTS_DIR, "runs", "stage2_mfskills")
# NOT IN PAPER (2026-10-14): the first run's results, for the before/after tables of the full retrain: its Stage 2
# adapter (the "before" of the explanation test, adapter name "run1_stage2") and its eval/ result files. In the
# project folder layout.json points to MODEL/Results/run1_2026-10-12; in the Colab package it is outputs/run1_reference.
RUN1_REFERENCE_DIR = _path("run1_reference_dir", os.path.join(OUTPUTS_DIR, "run1_reference"))
RUN1_STAGE2_DIR = os.path.join(RUN1_REFERENCE_DIR, "chordlogic_final_lora_best")

# --- Training parameter tables (Stage 1 and Stage 2 share everything but the
# epochs and learning rate) ---
_SHARED_TRAINING_ARGS = dict(
    per_device_train_batch_size=1,
    per_device_eval_batch_size=1,
    gradient_accumulation_steps=8,        # effective batch size 8
    lr_scheduler_type="cosine",
    warmup_steps=0.03,                    # paper: warmup_ratio 0.03 (transformers 5.x: float <1 = ratio)
    optim="paged_adamw_8bit",
    max_grad_norm=0.3,
    logging_steps=10,
    eval_strategy="steps",
    eval_steps=100,
    save_strategy="steps",
    save_steps=100,
    save_total_limit=3,
    load_best_model_at_end=True,
    metric_for_best_model="eval_loss",
    greater_is_better=False,              # implied by metric_for_best_model=eval_loss
    seed=SEED,
    gradient_checkpointing=GRADIENT_CHECKPOINTING,
    gradient_checkpointing_kwargs={"use_reentrant": False},  # NOT IN PAPER (modern PEFT-compatible setting)
    report_to="none",
)
# Stage 1: "2 initial epochs; early stopping if validation loss degrades"
STAGE1_TRAINING_ARGS = dict(_SHARED_TRAINING_ARGS, num_train_epochs=2, learning_rate=2e-4)
# Stage 2: "1 initial epoch; continue only if validation improves", lr 1e-5
STAGE2_TRAINING_ARGS = dict(_SHARED_TRAINING_ARGS, num_train_epochs=1, learning_rate=1e-5)

# NOT IN PAPER: the paper says "early stopping if validation loss degrades"
# without a patience. 3 consecutive evals (= 300 optimizer steps) without
# improvement is a common, conservative default.
EARLY_STOPPING_PATIENCE = 3

# Stage 1 early stopping. The first run (2026-10-10) turned it off and trained all 7,500 steps; the best checkpoint
# was still the one at step 3,700. The full retrain (2026-10-14, approved) goes back to the paper's rule: stop when the
# validation loss has not improved for 3 checks in a row. Stage 2 always uses it.
STAGE1_EARLY_STOPPING = True

# --- Stage 2 replay (NOT IN PAPER; added 2026-10-14 for the full retrain, approved) ---
# The first run's Stage 2 forgot the Stage 1 JSON answers (next-chord accuracy 59.67% -> 0%). Stage 2 now also trains
# on 3,129 Stage 1 training examples (5% of the Stage 2 mix), made by MFSKILLS/2 Preprocessing Code/build_replay.py.
# The file sits next to the MF-Skills files. The paper says the datasets are not merged: a documented deviation.
STAGE2_REPLAY_FILE = "stage2_replay_chordonomicon.jsonl"

# --- Stage 2 forgetting monitor (NOT IN PAPER; added 2026-10-14) ---
# Every FORGETTING_MONITOR_EVERY steps (and before the first step) Stage 2 measures what it still knows from Stage 1:
#   - the loss on FORGETTING_LOSS_EXAMPLES Chordonomicon validation examples (seeded pick);
#   - FORGETTING_PROBE_QUESTIONS next-chord validation questions answered greedily: valid JSON % and exact %.
# Written to <Stage 2 run folder>/monitor.jsonl. If valid JSON stays under FORGETTING_MIN_JSON_VALID % on
# FORGETTING_PATIENCE probes in a row from step FORGETTING_MIN_STEP on, Stage 2 saves and stops (exit code 4), so no
# more GPU time goes into a model that is forgetting the JSON answers. The environment variables exist for tests only.
FORGETTING_MONITOR_EVERY = int(os.environ.get("CHORDLOGIC_MONITOR_EVERY", "500"))
FORGETTING_LOSS_EXAMPLES = 200
FORGETTING_PROBE_QUESTIONS = 48
FORGETTING_MIN_JSON_VALID = float(os.environ.get("CHORDLOGIC_MONITOR_MIN_JSON", "50"))
FORGETTING_MIN_STEP = int(os.environ.get("CHORDLOGIC_MONITOR_MIN_STEP", "1500"))
FORGETTING_PATIENCE = 2
# --smoke: probe every 10 steps with a few examples, so the smoke test runs the monitor code on the real GPU
SMOKE_MONITOR_EVERY = 10
SMOKE_MONITOR_EXAMPLES = 8

# NOT IN PAPER (compute-feasibility decision, easily reversed): the paper sets
# eval_steps=100 with per_device_eval_batch_size=1 against the full validation
# split. Stage 2's validation split has ~14k examples, so a literal full eval
# every 100 steps would spend several times longer evaluating than training
# (see CONTINUATION_HANDOFF.md). The periodic in-training eval therefore uses a
# fixed, seeded random subset of the validation split; the FULL validation
# split is still evaluated once at the end. Set to None for the literal
# paper behaviour (full validation split at every eval). 500 examples keeps the
# eval-loss curve usable for early stopping while costing ~1/6 of a literal
# Stage 2 eval on a slow card like the GTX 1650.
EVAL_SUBSET_SIZE = 500

# --smoke mode (NOT IN PAPER): a few-minute end-to-end check on the real model
# before committing to the multi-hour run. Writes only to outputs/smoke_*.
SMOKE_TRAIN_EXAMPLES = 200
SMOKE_EVAL_EXAMPLES = 50
SMOKE_MAX_STEPS = 30
SMOKE_EVAL_SAVE_STEPS = 10

# NOT IN PAPER (added 2026-10-10, speed only): the next-chord test asks the model 16 questions at once instead of
# one by one. Answers are still greedy (no sampling). One by one took about 13 s per answer on a T4, so a
# 1,200-question test took about 4.5 hours. Set to 1 for the old one-by-one behaviour.
# 2026-10-14: CHORDLOGIC_EVAL_BATCH_SIZE overrides it (format_check.py --batch-size; e.g. 4 on a 4 GB GPU).
EVAL_BATCH_SIZE = int(os.environ.get("CHORDLOGIC_EVAL_BATCH_SIZE", "16"))

# NOT IN PAPER (added 2026-10-11): Top-k Next-Chord Accuracy (extra_eval.py --suite topk). The paper says "correct
# if the right next chord is in the top k generated candidates" but not how the candidates are made. We use beam
# search with 10 beams on the chord only, and keep the different chords, best first. 8 questions at once (each one
# becomes 10 beams, so the card works on 80 rows at a time).
TOPK_BEAMS = 10
TOPK_BATCH_SIZE = 8

# NOT IN PAPER (added 2026-10-14): the explanation-accuracy test (explanation_eval.py). The panel requires
# theory-correct explanations. EXPLANATION_EVAL_PER_GROUP questions for each (question type, major/minor) pair of the
# MF-Skills test split: 5 question types x 2 = 10 groups x 50 = 500 questions, seeded pick. The answers are checked
# by theory_facts.check() (numerals, invented chords, in/outside the key, chord jobs, guitar shapes).
EXPLANATION_EVAL_PER_GROUP = 50
EXPLANATION_SPOT_CHECK = 40  # answers written to a sheet for a person to check by hand


def hardware_args():
    """The paper's fp16=True and paged_adamw_8bit (bitsandbytes) both require a
    CUDA GPU. On a CPU-only machine (dry runs, structural tests) fall back to
    fp32 + plain AdamW instead of crashing."""
    import torch
    if torch.cuda.is_available():
        return {"fp16": True}
    return {"optim": "adamw_torch", "use_cpu": True}  # HF refuses to build training args without a GPU unless use_cpu=True
