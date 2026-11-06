# How to run ChordLogic-XAI with the fine-tuned model

This runs the web app (FretBot) on one Windows laptop with the team's fine-tuned model: Llama-3.2-3B-Instruct plus
the Run 3 LoRA adapter. Two programs run at the same time: the back end (Python, port 8000) and the front end
(Node, port 3000).

## 1. GPU or CPU

The launcher picks the mode by itself.

| Laptop | Mode | Speed (measured 2026-11-06) | Same setup as the paper? |
|---|---|---|---|
| NVIDIA GPU (4 GB or more) | 4-bit on the GPU | GTX 1650: model loads in 33 s; a progression in about 40 s, its explanation in 28 s, a next chord in 6 s | Yes |
| No NVIDIA GPU (AMD Radeon, Intel graphics) | CPU, bfloat16 | Ryzen 3 3200G (4 cores): model loads in 75 s and uses about 7 GB of memory; one progression request with its explanation took about 5.5 minutes. A newer 8-core laptop should be faster | Same adapter, but the base model is not 4-bit, so answers can differ slightly |

An AMD laptop uses CPU mode. The llama.cpp or Ollama setup used before is not used here: the app loads the model
itself through Python.

## 2. What you need

- Windows 10 or 11, 64-bit, with 16 GB of RAM.
- About 12 GB of free disk space: 6.4 GB for the base model, 1–3 GB for the Python packages, 0.3 GB for the web
  packages.
- Internet for the first setup only.
- Python 3.12 or 3.13, 64-bit (python.org).
- Node.js 20 or newer (nodejs.org, the LTS version).
- These two folders, side by side as in the team's Gitabase folder:

```
Gitabase\
  chordlogic-xai\                    the web app (this folder)
  ChordLogic DataPrePro & Model\
    MODEL\Results\retrain_2026-11-02\chordlogic_final_lora_best\    the Run 3 adapter (126 MB)
```

If the adapter is somewhere else, change the adapter path at the top of `server\start_real_model.cmd`.

## 3. One-time setup

In the commands, replace `C:\path\to\Gitabase` with the folder's real location.

1. If the folder came from another computer, delete `chordlogic-xai\server\.venv`. A Python environment works only on
   the computer that made it.
2. Make the Python environment and install the packages. If `py -3.12` is not found, use `py -3.13`.

   CPU (AMD laptop, no NVIDIA GPU):

   ```
   cd "C:\path\to\Gitabase\chordlogic-xai\server"
   py -3.12 -m venv .venv
   .venv\Scripts\python -m pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu
   .venv\Scripts\python -m pip install -r requirements-cpu.txt
   ```

   NVIDIA GPU: the same first two lines, then:

   ```
   .venv\Scripts\python -m pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cu130
   .venv\Scripts\python -m pip install -r requirements-gpu.txt
   ```

3. Install the web packages:

   ```
   cd "C:\path\to\Gitabase\chordlogic-xai"
   npm install
   ```

## 4. Start it (every time)

1. **Back end:** double-click `chordlogic-xai\server\start_real_model.cmd` and leave its window open.
   - The first start downloads the base model (about 6.4 GB) into `%USERPROFILE%\.cache\huggingface`. To put it on
     another drive, remove `rem` from the `HF_HOME` line at the top of the launcher.
   - The model then loads: 1–2 minutes on a CPU.
2. **Front end:** in a second terminal:

   ```
   cd "C:\path\to\Gitabase\chordlogic-xai"
   npm run dev
   ```

   Then open http://localhost:3000.
3. **Check that the fine-tuned model answers.** Check either of these:
   - The status bar at the top is green, "Fine-tuned model online", with "Run 3 LoRA adapter (0e82b706…)" and the
     device ("CPU (bfloat16, …)" or the GPU's name).
   - http://localhost:8000/api/health shows `"fine_tuned": true` and `"adapter_is_run3": true`.
4. **Ask FretBot**, for example "Give me a beginner chord progression in G major and explain it."
   - In CPU mode a reply can take several minutes. Send one message and wait: the model answers one message at a
     time.
   - Each reply names its source: "Fine-tuned model · checked by the guardrail", or "Safe Default" when the program
     had to write part of the answer.

To stop, close both windows (or press Ctrl+C in each).

## 5. If something goes wrong

| Problem | Fix |
|---|---|
| The launcher says "Python not found" | Do step 3.2 |
| The launcher says "Adapter not found" | Correct the adapter path at the top of `start_real_model.cmd` |
| Status bar red "Back end offline" | The back end window is closed or still starting, or another program uses port 8000 |
| Status bar amber "Mock mode" | The back end was started without the launcher; use `start_real_model.cmd` |
| Status bar amber "the adapter is NOT Run 3" | The path points to another run's adapter; use `retrain_2026-11-02\chordlogic_final_lora_best` |
| "No matching distribution found for torch==2.14.1" | Use 64-bit Python 3.12 or 3.13 |
| The download stops or the disk is full | Free about 8 GB, or set `HF_HOME` to another drive, then start again (the download resumes) |
| The laptop freezes, or the back end closes while loading | Not enough memory: close other programs, especially browsers with many tabs |

## 6. Notes for measuring

- The paper's model results (Tables 4.3–4.5) were measured in 4-bit on an NVIDIA GPU. CPU mode is a different
  setup: say so if you report anything measured with it.
- Each API answer has `timings_ms` (total, model, memory read and write) for Table 4.8; `server\locustfile.py` runs
  the load test. Measure Table 4.8 on the computer that serves the user test.
- No Hugging Face token is needed (the base model copy is public). Never put a token in a file.
- Do not commit `server\.venv`, the adapter or `server\data` to GitHub (they are git-ignored).
