# How to run ChordLogic-XAI with the fine-tuned model

This runs the web app (FretBot) on one Windows laptop with an NVIDIA GPU and the team's fine-tuned model:
Llama-3.2-3B-Instruct in 4-bit plus the Run 3 LoRA adapter. This is the setup of the paper's results.

Two programs run at the same time:
- the back end (Python, port 8000), which loads the model on the GPU;
- the front end (Node, port 3000), the web page.

Measured on a GTX 1650 (4 GB), 2026-11-06:
- the model loads in 33 s and uses about 2.5 GB of GPU memory;
- a progression takes about 40 s, its explanation 28 s, a next chord 6 s.

An RTX 3050 should be faster.

## 1. What you need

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

If the adapter is somewhere else, change the adapter path at the top of `server\start_real_model.cmd`.

## 2. One-time setup

In the commands, replace `C:\path\to\Gitabase` with the folder's real location.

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
4. Install the web packages:

   ```
   cd "C:\path\to\Gitabase\chordlogic-xai"
   npm install
   ```

## 3. Start it (every time)

Plug the laptop in: on battery, the GPU slows down.

1. **Back end:** double-click `chordlogic-xai\server\start_real_model.cmd` and leave its window open.
   - The first start downloads the base model (about 6.4 GB) into `%USERPROFILE%\.cache\huggingface`. To put it on
     another drive, remove `rem` from the `HF_HOME` line at the top of the launcher.
   - The model then loads in under a minute.
2. **Front end:** in a second terminal:

   ```
   cd "C:\path\to\Gitabase\chordlogic-xai"
   npm run dev
   ```

   Open http://localhost:3000.
3. **Check that the fine-tuned model answers.** Check either of these:
   - The status bar at the top is green, "Fine-tuned model online", with "Run 3 LoRA adapter (0e82b706…) on NVIDIA
     GeForce RTX 3050…".
   - http://localhost:8000/api/health shows `"fine_tuned": true`, `"adapter_is_run3": true` and the GPU's name.
4. **Ask FretBot**, for example "Give me a beginner chord progression in G major and explain it."
   - Each reply names its source: "Fine-tuned model · checked by the guardrail", or "Safe Default" when the program
     had to write part of the answer.
   - The model answers one message at a time.

To stop, close both windows (or press Ctrl+C in each).

**Before a demo:** start the back end at least 5 minutes early, check the green status bar, and send one test
message, so that the first audience question is not the first answer.

## 4. If something goes wrong

| Problem | Fix |
|---|---|
| The launcher says "Python not found" | Do step 2.2 |
| The launcher says "Adapter not found" | Correct the adapter path at the top of `start_real_model.cmd` |
| The back end stops with "No CUDA GPU" | Step 2.3 printed `False`: update the NVIDIA driver, or reinstall torch with the `cu130` line |
| Status bar red "Back end offline" | The back end window is closed or still loading, or another program uses port 8000 |
| Status bar amber "Mock mode" | The back end was started without the launcher; use `start_real_model.cmd` |
| Status bar amber "the adapter is NOT Run 3" | The path points to another run's adapter; use `retrain_2026-11-02\chordlogic_final_lora_best` |
| "CUDA out of memory" | Close other programs that use the GPU (games, video editors, other model tools such as Ollama), then restart the back end |
| "No matching distribution found for torch==2.14.1" | Use 64-bit Python 3.12 or 3.13 |
| The download stops or the disk is full | Free about 8 GB, or set `HF_HOME` to another drive, then start again (the download resumes) |

## 5. Notes for measuring

- This is the paper's setup (4-bit on an NVIDIA GPU). The answers are sampled, so single replies vary from run to
  run.
- Each API answer has `timings_ms` (total, model, memory read and write) for Table 4.8; `server\locustfile.py` runs
  the load test.
- No Hugging Face token is needed (the base model copy is public). Never put a token in a file.
- Do not commit `server\.venv`, the adapter or `server\data` to GitHub (they are git-ignored).
