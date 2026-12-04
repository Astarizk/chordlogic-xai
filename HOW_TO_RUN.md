# How to run ChordLogic-XAI (FretBot)

FretBot is two programs: the back end (Python, port 8000), which runs the model and the guardrail, and the front end
(Node, port 3000), the web page. **One script starts both from one terminal:** `start_fretbot.cmd` in this folder.

**Double-click `start_fretbot.cmd` on either PC.** It finds the GPU by itself and picks the mode:

| PC | Mode it picks | What answers |
|---|---|---|
| AMD desktop (RX 6600), no NVIDIA GPU | `llamacpp` | the fine-tuned model through llama.cpp |
| NVIDIA laptop | `real` | the fine-tuned model on the GPU: **the setup of the paper's results** |
| NVIDIA PC without the PyTorch setup, with `ChordLogic-Local` | `llamacpp` | the fine-tuned model through llama.cpp |

On an NVIDIA PC the script uses real mode only when the PyTorch environment and the Run 3 adapter folder are both
there; otherwise it uses llama.cpp. It looks for `ChordLogic-Local` and `ChordLogic DataPrePro & Model` inside the
clone folder and next to it. Groupmates: see `docs\GROUPMATE_SETUP.md`.

`-Mode` is only needed to force a mode: `-Mode llamacpp`, `-Mode real` or `-Mode mock` (a stand-in, no model, for front-end
work on any computer), for example `.\start_fretbot.cmd -Mode mock`.

## Start it (every time)

1. Open one terminal in the `chordlogic-xai` folder (in File Explorer: right-click the folder, "Open in Terminal").
   Or just double-click `start_fretbot.cmd`.
2. Run:

   ```
   .\start_fretbot.cmd
   ```

   The script:
   - checks the files and tools it needs and says what is missing;
   - on the first run, makes `server\.venv` and installs the packages (AMD and mock modes; the NVIDIA laptop needs
     the one-time setup below);
   - starts the back end and waits until the model is loaded;
   - prints `model`, `fine_tuned` and `adapter_is_run3` from http://localhost:8000/api/health;
   - starts the web page and opens http://localhost:3000 in the browser.
3. **To stop, press Ctrl+C in that terminal.** It stops the back end, the web page and llama.cpp's server. If the
   window then asks "Terminate batch job (Y/N)?", type `Y`.

The back end's and the web page's messages both show in the same terminal.

## AMD desktop (llama.cpp)

This runs the team's fine-tuned model on a PC **without an NVIDIA GPU**, such as the AMD RX 6600 desktop. It uses
llama.cpp (Vulkan) from the `ChordLogic-Local` folder instead of PyTorch.

What is the same as the NVIDIA setup: the Run 3 adapter, the prompts, the generation settings, and every guardrail
check (rule engine, Music21, the chord dictionary, Pydantic).
What is different: the 4-bit base model file is Ollama's `llama3.2:3b` (Q4_K_M GGUF), not bitsandbytes nf4, so the
answers can differ a little from the paper's Colab results. **Report the paper's numbers from the NVIDIA setup only.**

The adapter file `ChordLogic-Local\adapters_gguf\final_model\adapter.gguf` is exactly Run 3's adapter converted with
`to_gguf.py` (checked 2026-11-29: converting `chordlogic_final_lora_best` again gives the same file, SHA-256
`b180bb8f…`). The status bar turns green only when the file matches.

### What you need

- The `ChordLogic-Local` folder (llama.cpp and the adapter). The script looks for it next to `chordlogic-xai`
  (`GitaBase\ChordLogic-Local`). If it is somewhere else, set its path before you start:

  ```
  $env:CHORDLOGIC_LOCAL = "D:\path\to\ChordLogic-Local"
  .\start_fretbot.cmd
  ```

- Ollama with `llama3.2:3b` pulled (`ollama pull llama3.2:3b`). Ollama itself does not need to be running.
- Python 3.12 or newer and Node.js 20 or newer.

### One-time setup

Nothing more: the first `start_fretbot.cmd` makes `server\.venv`, installs `server\requirements.txt` (FastAPI,
Uvicorn, Pydantic, Music21; no PyTorch, no CUDA) and runs `npm install`.

### Check

The status bar should be green: **"Fine-tuned model online (llama.cpp)"**, on AMD Radeon RX 6600. The terminal and
http://localhost:8000/api/health show `model = llamacpp`, `fine_tuned = True`, `adapter_is_run3 = True`.

### Speed

On the RX 6600 (2026-12-02) a chord lookup takes about 2 s, a progression with its explanation about 7 to 8 s, an
explanation about 6 s and a next chord about 6 s. The model writes about 31 tokens per second. The back end starts
llama.cpp with flash attention on and gives one short warm-up answer before the first learner asks something. To
time it yourself, start FretBot and run `server\.venv\Scripts\python server\time_answers.py` in another terminal.
See `docs\HOW_TO_MAKE_FRETBOT_FASTER.txt` for what was tried and what would make it faster.

## NVIDIA laptop (real mode, the paper's setup)

This runs Llama-3.2-3B-Instruct in 4-bit plus the Run 3 LoRA adapter on an NVIDIA GPU.

Measured on a GTX 1650 (4 GB), 2026-11-06:
- the model loads in 33 s and uses about 2.5 GB of GPU memory;
- a progression takes about 40 s, its explanation 28 s, a next chord 6 s.

An RTX 3050 should be faster.

### What you need

- **Computer:** Windows 10 or 11, 64-bit, with an NVIDIA GPU with 4 GB or more (for example an RTX 3050).
- **NVIDIA driver 580 or newer.** In a terminal, `nvidia-smi` shows the driver version. If it is older, update it
  with the NVIDIA App or from nvidia.com.
- **Disk:** about 12 GB free: 6.4 GB for the base model, about 3 GB for the Python packages, 0.3 GB for the web
  packages.
- **Internet:** for the first setup only.
- **Software:**
  - Python 3.12 or 3.13, 64-bit (python.org);
  - Node.js 20 or newer (nodejs.org, the LTS version).
- **These two folders, side by side** as in the team's Gitabase folder:

```
Gitabase\
  chordlogic-xai\                    the web app (this folder)
  ChordLogic DataPrePro & Model\
    MODEL\Results\retrain_2026-11-02\chordlogic_final_lora_best\    the Run 3 adapter (126 MB)
```

If the adapter is somewhere else, set its path before you start:

```
$env:CHORDLOGIC_ADAPTER_DIR = "D:\path\to\chordlogic_final_lora_best"
.\start_fretbot.cmd
```

The same works for `CHORDLOGIC_PYTHON` (another Python environment) and `HF_HOME` (put the 6.4 GB base-model download
on another drive).

### One-time setup

The GPU packages are not installed by the script. In the commands, replace `C:\path\to\Gitabase` with the folder's
real location.

1. If the folder came from another computer, delete `chordlogic-xai\server\.venv`. A Python environment works only on
   the computer that made it.
2. Make the Python environment and install the GPU packages. If `py -3.12` is not found, use `py -3.13`.

   ```
   cd "C:\path\to\Gitabase\chordlogic-xai\server"
   py -3.12 -m venv .venv
   .venv\Scripts\python -m pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cu130
   .venv\Scripts\python -m pip install -r requirements-gpu.txt
   ```

3. Check that Python sees the GPU:

   ```
   .venv\Scripts\python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
   ```

   It must print `True` and the GPU's name, for example `NVIDIA GeForce RTX 3050 Laptop GPU`. If it prints `False`,
   update the NVIDIA driver; on a laptop, also set Windows to use the NVIDIA GPU for Python (Settings, System,
   Display, Graphics).

The first `start_fretbot.cmd` on the laptop runs `npm install` by itself.

### Start and check

Plug the laptop in: on battery, the GPU slows down. Then double-click `start_fretbot.cmd` (it picks real mode on an NVIDIA GPU once the setup above is done).

- The first start downloads the base model (about 6.4 GB) into `%USERPROFILE%\.cache\huggingface`. The script waits
  up to an hour for it. After that the model loads in under a minute.
- **Check that the fine-tuned model answers.** Check either of these:
  - The status bar at the top is green, "Fine-tuned model online", with "Run 3 LoRA adapter (0e82b706…) on NVIDIA
    GeForce RTX 3050…".
  - The terminal (or http://localhost:8000/api/health) shows `fine_tuned = True`, `adapter_is_run3 = True` and the
    GPU's name.
- **Ask FretBot**, for example "Give me a beginner chord progression in G major and explain it."
  - Each reply names its source: "Fine-tuned model · checked by the guardrail", or "Safe Default" when the program
    had to write part of the answer.
  - The model answers one message at a time.

**Before a demo:** start FretBot at least 5 minutes early, check the green status bar, and send one test message, so
that the first audience question is not the first answer.

## Mock mode (front-end work, any computer)

`.\start_fretbot.cmd -Mode mock` needs only Python 3.12+ and Node.js. A stand-in writes valid chords of the key and
the rule engine's explanation; the status bar is amber "Mock mode". Nothing to set up: the first run installs
everything.

## Chord sounds and left-handed view

These run in the browser only. FretBot's answers still come from the back end (the fine-tuned Llama 3.2 3B + LoRA),
so start it the same way as above.

- **Play a chord:** pick a chord (from FretBot, the related chords or the chord library). Use Strum down, Strum up,
  Chuck or Arp above the fretboard, or the small Play button on each chord diagram.
- **Play one note:** tap any string at any fret on the fretboard.
- **Left-handed:** the Right-handed / Left-handed switch above the fretboard mirrors the fretboard and the chord
  diagrams.
- **Chord library:** the 60 chords of the paper's chord level tables (Level 1: 8, Level 2: 24, Level 3: 28), from
  `server\chord_library.py`. FretBot's answer to "Show me all the chords" lists the same 60. After changing a chord
  there, run `server\.venv\Scripts\python server\export_chord_library.py` to update `src\data\chordLibrary.json`.
- **Sound files:** `public\samples\acoustic_guitar_steel\` (Fluid R3 GM soundfont, CC BY 3.0, credited in the page
  footer). If they cannot load, a simple built-in guitar synth plays instead. Details: `docs\AUDIO.md`.

## Chord list questions ("Show me all the chords")

FretBot answers a question that asks for a list of chords in two parts:

1. The list itself always comes from the chord library (`server/chord_library.py`), so no chord is missing or made up.
2. Before the list, the fine-tuned Llama 3.2 3B + LoRA writes a short note (2 to 4 sentences, at most 120 tokens):
   why these chords are at this level, which ones to learn first, and a practice tip. The guardrail checks every
   sentence: only chords from the list, the right open or barre shape, the right level, no song, mood or capo talk,
   and for a key the paper's checker and Music21. A bad sentence is dropped. If too little is left, the model gets
   one more try. After that the list is shown alone.

The chat label says where the reply came from:

| Label | Meaning |
|---|---|
| Fine-tuned model · list from chord library · checked by guardrail | the model's checked note, then the library list |
| List from chord library — the model's note failed the checks, so it is left out | the list alone |
| Chord library only — the model is offline | llama-server is not running; the list alone |

| The learner asks | FretBot lists |
|---|---|
| "Show me all the chords", "show me the list of chords", "what chords do you know?", "chord list pls" | all 60 chords, by level |
| "what are the hard chords?", "difficult chords", "which chords are advanced" | Level 3 (28 barre chords) |
| "easy chords", "beginner chords", "what should I learn first" | Level 1 (8 chords) |
| "medium chords", "intermediate chords", "level 2 chords" | Level 2 (24 chords) |
| "show me minor chords", "all 7th chords", "maj7 chords", "slash chords" | that type |
| "barre chords", "open chords" | that shape (barre chords start with the easy F) |
| "list all chords in G", "what chords are in Em?" | the chords of that key, with numerals |

Small typos are fixed first ("chrods", "cords", "lsit", "dificult"). FretBot reads English only.

These still go to the model or to their usual answer: progressions ("give me chords in G", "what goes with Am",
"chords for a sad song"), "what are 7th chords?" (what they are), "how do I play F", "a barre chord" (one example)
and "which of these chords ...".

**To add a word,** edit `server\chord_list_words.py`. It has one list for each kind of word: the chord word, list
words, level words, type words, shape words, other small words a list question may contain (`OTHER_OK_WORDS`), and
words that mean the question is about something else (`NOT_A_LIST`). Then run the tests:
`server\.venv\Scripts\python -m pytest server\tests\test_chord_list_words.py`. Add the new wording to the test list
in that file too.

Note: "intermediate" means Level 2 here (Beginner-plus). Only "early intermediate" or "hard" words mean Level 3, the
level named Early-intermediate.

## If something goes wrong

| Problem | Fix |
|---|---|
| "Port 8000 (or 3000, 8081) is already in use" | FretBot is already running in another window, or an old one did not stop. Close that window, or end the process the message names in Task Manager |
| "Python 3.12 or newer was not found" | Install Python from python.org |
| "Node.js (npm) was not found" | Install Node.js LTS from nodejs.org, then open a new terminal |
| "pip install failed" | `server\.venv` may come from another computer: delete it and start again |
| "llama.cpp not found" | Set `CHORDLOGIC_LOCAL` to the `ChordLogic-Local` folder (AMD section) |
| "The base model was not found" | Run `ollama pull llama3.2:3b` |
| "The back end stopped while starting" in AMD mode | Read `server\data\llama-server.log` |
| Port 8081 is busy (AMD) | Set `$env:CHORDLOGIC_LLAMA_PORT = "8082"` before starting |
| "Python not found" in real mode | Do the NVIDIA one-time setup, step 2 |
| "Adapter not found" in real mode | Set `CHORDLOGIC_ADAPTER_DIR` to the `chordlogic_final_lora_best` folder |
| The back end stops with "No CUDA GPU" | Step 3 printed `False`: update the NVIDIA driver, or reinstall torch with the `cu130` line |
| Status bar red "Back end offline" | The back end is still loading or stopped: read the terminal |
| Status bar amber "Mock mode" | You started with `-Mode mock` |
| Status bar amber "the adapter is NOT Run 3" | The path points to another run's adapter; use `retrain_2026-11-02\chordlogic_final_lora_best` |
| "CUDA out of memory" | Close other programs that use the GPU (games, video editors, other model tools such as Ollama), then start again |
| "No matching distribution found for torch==2.14.1" | Use 64-bit Python 3.12 or 3.13 |
| The download stops or the disk is full | Free about 8 GB, or set `HF_HOME` to another drive, then start again (the download resumes) |
| "running scripts is disabled on this system" | Run `start_fretbot.cmd`, not `start_fretbot.ps1`: the `.cmd` allows the script for this run only |

## Notes for measuring

- The paper's setup is real mode (4-bit on an NVIDIA GPU). The answers are sampled, so single replies vary from run to
  run.
- Each API answer has `timings_ms` (total, model, memory read and write) for Table 4.8; `server\locustfile.py` runs
  the load test.
- No Hugging Face token is needed (the base model copy is public). Never put a token in a file.
- Do not commit `server\.venv`, the adapter or `server\data` to GitHub (they are git-ignored).
