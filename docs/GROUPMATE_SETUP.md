# FretBot on a groupmate's PC (NVIDIA GPU)

The GitHub repository has the app's code only. The model files are too big for GitHub and are not in it, so a fresh
clone cannot run the fine-tuned model by itself. This guide says what to get from Jay, where to put it, and how to
start FretBot on the fine-tuned model.

In this guide, **"your clone folder"** is the folder you cloned from GitHub: the one that has `start_fretbot.cmd`,
`server` and `src` in it. Its name does not matter (it can be `chordlogic-xai`, `GitHub` or anything else).

## Why you saw "offline"

- The model files were missing, so the start script stopped with an error, the back end never started, and the page
  showed **"Back end offline"**. The same happens if you start only the web page (`npm run dev`).
- The page on **chordlogic-xai.vercel.app** does not use your PC. It was built to talk to a temporary internet link
  (a Cloudflare tunnel) that no longer works, so it always says "Back end offline". Use **http://localhost:3000**,
  which `start_fretbot.cmd` opens for you.

## What you need

| What | Where it comes from | Size |
|---|---|---|
| The code | GitHub: clone or pull `Astarizk/chordlogic-xai` | small |
| `ChordLogic-Local.zip`: llama.cpp (Vulkan build) and the Run 3 adapter | Jay's Google Drive | 122 MB |
| The base model, Llama 3.2 3B | Ollama: `ollama pull llama3.2:3b` (or the file from Jay's Drive) | 2.0 GB |
| Python 3.12 or 3.13 (64-bit) and Node.js 20 or newer | python.org and nodejs.org | |

`ChordLogic-Local.zip` holds `llama.cpp\` (53 files, 99 MB) and `adapters_gguf\final_model\adapter.gguf` (93 MB).
The adapter is the part your group trained; it only comes from Jay.

## 1. Put the folders in place

Unzip `ChordLogic-Local.zip`. Put the `ChordLogic-Local` folder **inside** your clone folder **or next to** it.
Both work:

```
Layout 1: next to the clone              Layout 2: inside the clone

AnyFolder\                               AnyFolder\
  chordlogic-xai\   (your clone)           GitHub\   (your clone)
    start_fretbot.cmd                        start_fretbot.cmd
    server\  src\  ...                       server\  src\  ...
  ChordLogic-Local\                          ChordLogic-Local\
    llama.cpp\llama-server.exe                 llama.cpp\llama-server.exe
    adapters_gguf\final_model\adapter.gguf     adapters_gguf\final_model\adapter.gguf
```

Check that `llama-server.exe` is at `ChordLogic-Local\llama.cpp\llama-server.exe`, not one folder deeper (some unzip
tools add an extra `ChordLogic-Local` folder).

Inside the clone is safe: `.gitignore` keeps `ChordLogic-Local`, `ChordLogic DataPrePro & Model`, `*.gguf` and
`*.zip` out of git, so these big files are never committed or pushed by mistake.

## 2. Get the base model

- **With Ollama (easiest):** install Ollama from https://ollama.com/download (or run `winget install Ollama.Ollama`),
  **open a new terminal**, then run `ollama pull llama3.2:3b`. Check with `ollama list`. This puts the file where
  FretBot looks for it. Ollama does not need to stay open.
- **From Jay's Drive (no Ollama):** the file is named
  `sha256-dde5aa3fc5ffc17176b5e8bdc82f587b24b2678c6c66101bf7da77af9f7ccdff` (2.0 GB). Put it in
  `C:\Users\<you>\.ollama\models\blobs\` (make the folders) with its name unchanged. Or put it anywhere and tell
  FretBot where it is before you start:

  ```
  $env:CHORDLOGIC_LLAMA_BASE_GGUF = "D:\path\to\sha256-dde5aa3fc5ffc17176b5e8bdc82f587b24b2678c6c66101bf7da77af9f7ccdff"
  ```

## 3. Start FretBot

Double-click `start_fretbot.cmd` in your clone folder, or open a terminal in your clone folder and run:

```
.\start_fretbot.cmd
```

The script looks at your PC and picks the mode by itself. On an NVIDIA PC without the PyTorch setup it prints:

```
Found NVIDIA GPU, but real mode is not set up on this PC, so FretBot uses llama.cpp (the same fine-tuned model).
```

The first run makes `server\.venv` and runs `npm install` (internet needed once). Then the browser opens
http://localhost:3000.

If it still picks another mode, you can force llama.cpp: `.\start_fretbot.cmd -Mode llamacpp`.

## 4. Check that it is the fine-tuned model

- The status bar at the top is **green**: "Fine-tuned model online (llama.cpp)", and the detail line ends with your
  card's name, for example "on NVIDIA GeForce RTX 3050 Laptop GPU (llama.cpp, Vulkan)".
- Or open http://localhost:8000/api/health: `"model": "llamacpp"`, `"fine_tuned": true`, `"adapter_is_run3": true`.
- Ask "what are the hard chords?". The label above the reply says "Fine-tuned model · list from chord library ·
  checked by guardrail".

If the detail line names no GPU, update the NVIDIA driver (Vulkan comes with it) and start again.

## Faster on NVIDIA (optional): llama.cpp's CUDA build

Jay's llama.cpp is the Vulkan build, which works on NVIDIA cards. The CUDA build is usually faster on NVIDIA:

1. Go to https://github.com/ggml-org/llama.cpp/releases and open the latest release.
2. Download two files from its "Assets":
   - `llama-bXXXX-bin-win-cuda-12.4-x64.zip` (the program; bXXXX is the release number);
   - `cudart-llama-bin-win-cuda-12.4-x64.zip` (the CUDA files it needs).
   A newer CUDA version in the name (for example 13.x) also works if your NVIDIA driver is new.
3. Unzip **both** into one empty folder, for example `ChordLogic-Local\llama.cpp-cuda\`.
4. Point FretBot to it, then start:

   ```
   $env:CHORDLOGIC_LLAMA_DIR = "D:\path\to\ChordLogic-Local\llama.cpp-cuda"
   .\start_fretbot.cmd
   ```

The adapter and the base model stay the same. The detail line then ends with "(llama.cpp, CUDA)".

## Real mode (PyTorch, the paper's setup)

This is the setup of the paper's measured results. It needs more setup:

- the Run 3 adapter folder from Jay, `ChordLogic DataPrePro & Model\MODEL\Results\retrain_2026-11-02\chordlogic_final_lora_best\`
  (126 MB), inside or next to your clone folder (or set `$env:CHORDLOGIC_ADAPTER_DIR` to it);
- the one-time GPU setup in HOW_TO_RUN.md (Python environment with CUDA PyTorch);
- internet on the first start: it downloads the base model (about 6.4 GB, public, no token needed).

When both the adapter folder and the PyTorch environment are there, `start_fretbot.cmd` picks real mode by itself.
`-Mode real` forces it.

## What your PC needs

| | llama.cpp | Real mode |
|---|---|---|
| GPU memory | about 3 GB | about 3 to 4 GB |
| RAM | 8 GB or more | 16 GB is safer |
| Disk | about 2.5 GB | about 7 GB |

With no usable GPU, llama.cpp still runs on the CPU, but each answer takes much longer.

## Common problems

| You see | Do this |
|---|---|
| "Back end offline" on the page | The back end is not running. Start with `start_fretbot.cmd` (not `npm run dev` alone) and read the red ERROR line in the terminal. On chordlogic-xai.vercel.app it is always offline: use http://localhost:3000. |
| `ERROR: The fine-tuned model is not set up on this PC. Not found: ...` | The script lists every file it looked for. Put `ChordLogic-Local` inside or next to your clone folder (step 1). |
| `ERROR: Adapter not found: ...chordlogic_final_lora_best` | This was the old script picking real mode. Pull the latest code, or start with `.\start_fretbot.cmd -Mode llamacpp`. |
| `ERROR: llama.cpp not found` | `ChordLogic-Local` is not inside or next to your clone folder, or `llama-server.exe` is one folder too deep. Fix the folders (step 1), or set `$env:CHORDLOGIC_LOCAL`. |
| `ERROR: The base model was not found` | Run `ollama pull llama3.2:3b`, or set `$env:CHORDLOGIC_LLAMA_BASE_GGUF` (step 2). |
| `'ollama' is not recognized` | Ollama is not installed, or the terminal was open before you installed it. Install it, then open a new terminal. |
| `ERROR: Python not found ... GPU environment` | Real mode was chosen but PyTorch is not set up. Start with `.\start_fretbot.cmd -Mode llamacpp`. |
| `Port 8000 (or 3000, 8081) is already in use` | FretBot is already running in another window. Close it first. |
| Status bar amber, "Mock mode" | It was started with `-Mode mock`. Start again without it. |
| A chord list reply says "Chord library only — the model is offline" | llama-server stopped. Close FretBot (Ctrl+C) and start it again. |

Only open http://localhost:3000 on your own PC. "localhost" always means the PC you are sitting at, so Jay's
FretBot cannot be reached by typing localhost on another PC.
