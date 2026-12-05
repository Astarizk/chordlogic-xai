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
# "real" = the fine-tuned model (4-bit base + the Run 3 adapter) on an NVIDIA GPU;
# "llamacpp" = the same fine-tuned adapter through llama.cpp, for a PC without an NVIDIA GPU (llamacpp_engine.py).
MODEL_MODE = _env("CHORDLOGIC_MODEL_MODE", "mock")
MOCK_KIND = _env("CHORDLOGIC_MOCK_KIND", "good")  # "broken" makes every model answer fail (tests the Safe Default)
ADAPTER_DIR = _env("CHORDLOGIC_ADAPTER_DIR", "")  # the folder chordlogic_final_lora_best (Run 3)
# SHA-256 of Run 3's adapter_model.safetensors (MODEL/Results/retrain_2026-11-02/chordlogic_final_lora_best/):
# /api/health reports whether the loaded adapter is exactly this file.
RUN3_ADAPTER_SHA256 = _env("CHORDLOGIC_EXPECTED_ADAPTER_SHA256",
                           "0e82b706a1d47d606eb85ddc8242318637cc51a9c57e4290c606fba7a22a32ce")
BASE_MODEL_ID = os.environ["CHORDLOGIC_MODEL_ID"]

# llamacpp mode (llamacpp_engine.py, HOW_TO_RUN.md). The defaults fit the team's folder: ChordLogic-Local next to
# chordlogic-xai, and Ollama's llama3.2:3b file in the user's .ollama folder.
_LOCAL_DIR = SERVER_DIR.parent.parent / "ChordLogic-Local"
LLAMA_DIR = _env("CHORDLOGIC_LLAMA_DIR", str(_LOCAL_DIR / "llama.cpp"))
LLAMA_BASE_GGUF = _env("CHORDLOGIC_LLAMA_BASE_GGUF", str(
    Path.home() / ".ollama" / "models" / "blobs" / "sha256-dde5aa3fc5ffc17176b5e8bdc82f587b24b2678c6c66101bf7da77af9f7ccdff"))
LLAMA_ADAPTER_GGUF = _env("CHORDLOGIC_LLAMA_ADAPTER_GGUF", str(_LOCAL_DIR / "adapters_gguf" / "final_model" / "adapter.gguf"))
LLAMA_PORT = int(_env("CHORDLOGIC_LLAMA_PORT", "8081"))
# SHA-256 of Run 3's adapter in llama.cpp format: what ChordLogic-Local/to_gguf.py makes from the Run 3 file above
# (checked 2026-11-29: converting it again gives exactly this file).
RUN3_GGUF_SHA256 = _env("CHORDLOGIC_EXPECTED_GGUF_SHA256",
                        "b180bb8f7c400b1cd26c71687d20dd942cad75041cdec43784937bbbd396b4f7")

SESSION_DIR = Path(_env("CHORDLOGIC_SESSION_DIR", str(SERVER_DIR / "data" / "sessions")))
ALLOWED_ORIGINS = [o.strip() for o in _env("CHORDLOGIC_ALLOWED_ORIGINS",
                                           "http://localhost:3000,http://localhost:5173").split(",") if o.strip()]

# Paper: SESSION_COMPRESSION_THRESHOLD = int(0.75 * MAX_PROMPT_TOKENS); the budget is the model's training length.
MAX_PROMPT_TOKENS = int(_env("CHORDLOGIC_MAX_PROMPT_TOKENS", "1024"))
# Paper: the retrieved memory is added to the system prompt as a "Relevant learner context" block. The app test
# (74.4%) was run without it; set 0 to switch the block off.
MEMORY_IN_PROMPT = _env("CHORDLOGIC_MEMORY_IN_PROMPT", "1") == "1"

# Shorter answers (2026-12-02, for speed): the teacher prompt asks for about 4 to 6 sentences and an explanation stops
# at 300 tokens, cut back to its last full sentence. CHORDLOGIC_SHORT_ANSWERS=0 gives back the paper's setup exactly
# (no prompt line, 512 tokens, no trimming). CHORDLOGIC_EXPLAIN_MAX_TOKENS changes only the token limit.
SHORT_ANSWERS = _env("CHORDLOGIC_SHORT_ANSWERS", "1") == "1"
EXPLAIN_MAX_TOKENS = int(_env("CHORDLOGIC_EXPLAIN_MAX_TOKENS", "300" if SHORT_ANSWERS else "512"))
# POST /api/generate/stream sends the explanation's words while the model writes them (a draft), then the checked
# answer. Set 0 to send only the checked answer.
STREAM_DRAFTS = _env("CHORDLOGIC_STREAM", "1") == "1"

# The one on/off switch for the changes of 2026-12-05 (CHORDLOGIC_V2):
#   1 (the default) = version 2: follow-ups use session memory, more ways of asking are understood, a key is picked
#     from the easy keys when none is named, every chord question goes to the model with the guardrail, answers stay
#     inside the study's 60 chords, and the teacher prompt has the professional tone.
#   0 = the evaluated version, exactly as it was before 2026-12-05 (start_fretbot_evaluated.cmd sets this).
# The code reads settings.V2 when it answers, so the tests can switch it.
V2 = _env("CHORDLOGIC_V2", "1") == "1"
VERSION_NAME = "v2" if V2 else "evaluated"
# Version 2 only: a short model note on top of a chord lookup ("Show me a G chord") or a music word ("What is a
# capo?"). Off by default (Jay, 2026-12-05): those answers come straight from the dictionary and the glossary, with no
# model, so they are instant and always correct. Set 1 to turn the notes back on.
MODEL_NOTES = _env("CHORDLOGIC_MODEL_NOTES", "0") == "1"

DEBUG = _env("CHORDLOGIC_DEBUG", "0") == "1"  # enables POST /api/debug/raw (local prompt tuning only)
RATE_LIMIT_PER_MINUTE = int(_env("CHORDLOGIC_RATE_LIMIT_PER_MINUTE", "20"))  # per session and per client address
MAX_PROMPT_CHARS = 500
