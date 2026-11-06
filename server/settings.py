"""Server settings, read from environment variables (the names and defaults are listed in .env.example).

Importing this module also puts model_code/ on the import path, so the server uses exactly the files that produced
the paper's results (copied unchanged from the project's MODEL/Training Code/, see model_code/SHA256SUMS.txt).
"""

import os
import sys
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
MODEL_CODE_DIR = SERVER_DIR / "model_code"
if str(MODEL_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(MODEL_CODE_DIR))

# The public copy of the base model (no Hugging Face token needed). model_code/config.py reads this variable when
# it is imported, so it must be set before any model_code module is loaded.
os.environ.setdefault("CHORDLOGIC_MODEL_ID", "unsloth/Llama-3.2-3B-Instruct")


def _env(name, default):
    return os.environ.get(name, default)


# "mock" = no GPU: a stand-in writes valid chords and the rule engine's explanation (for building the front end);
# "real" = the fine-tuned model (the base + the Run 3 adapter): 4-bit on an NVIDIA GPU, or on the CPU (see DEVICE).
MODEL_MODE = _env("CHORDLOGIC_MODEL_MODE", "mock")
MOCK_KIND = _env("CHORDLOGIC_MOCK_KIND", "good")  # "broken" makes every model answer fail (tests the Safe Default)
ADAPTER_DIR = _env("CHORDLOGIC_ADAPTER_DIR", "")  # the folder chordlogic_final_lora_best (Run 3)
# Where the real model runs: "auto" = an NVIDIA GPU if there is one (4-bit, the paper's setup), otherwise the CPU;
# "cuda" = the GPU only; "cpu" = the CPU (computers without an NVIDIA GPU, such as AMD laptops; slower).
DEVICE = _env("CHORDLOGIC_DEVICE", "auto")
# The base model's number format on the CPU: "bfloat16" (about 7 GB of memory) or "float32" (about 13 GB).
CPU_DTYPE = _env("CHORDLOGIC_CPU_DTYPE", "bfloat16")
# SHA-256 of Run 3's adapter_model.safetensors (MODEL/Results/retrain_2026-11-02/chordlogic_final_lora_best/):
# /api/health reports whether the loaded adapter is exactly this file.
RUN3_ADAPTER_SHA256 = _env("CHORDLOGIC_EXPECTED_ADAPTER_SHA256",
                           "0e82b706a1d47d606eb85ddc8242318637cc51a9c57e4290c606fba7a22a32ce")
BASE_MODEL_ID = os.environ["CHORDLOGIC_MODEL_ID"]

SESSION_DIR = Path(_env("CHORDLOGIC_SESSION_DIR", str(SERVER_DIR / "data" / "sessions")))
ALLOWED_ORIGINS = [o.strip() for o in _env("CHORDLOGIC_ALLOWED_ORIGINS",
                                           "http://localhost:3000,http://localhost:5173").split(",") if o.strip()]

# Paper: SESSION_COMPRESSION_THRESHOLD = int(0.75 * MAX_PROMPT_TOKENS); the budget is the model's training length.
MAX_PROMPT_TOKENS = int(_env("CHORDLOGIC_MAX_PROMPT_TOKENS", "1024"))
# Paper: the retrieved memory is added to the system prompt as a "Relevant learner context" block. The app test
# (74.4%) was run without it; set 0 to switch the block off.
MEMORY_IN_PROMPT = _env("CHORDLOGIC_MEMORY_IN_PROMPT", "1") == "1"

DEBUG = _env("CHORDLOGIC_DEBUG", "0") == "1"  # enables POST /api/debug/raw (local prompt tuning only)
RATE_LIMIT_PER_MINUTE = int(_env("CHORDLOGIC_RATE_LIMIT_PER_MINUTE", "20"))  # per session and per client address
MAX_PROMPT_CHARS = 500
