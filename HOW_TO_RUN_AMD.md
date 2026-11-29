# How to run ChordLogic-XAI on the AMD PC (llama.cpp)

This runs the web app (FretBot) with the team's fine-tuned model on a PC **without an NVIDIA GPU**, such as the
AMD RX 6600 desktop. It uses llama.cpp (Vulkan) from the `ChordLogic-Local` folder instead of PyTorch.

What is the same as the NVIDIA setup (`HOW_TO_RUN.md`): the Run 3 adapter, the prompts, the generation settings,
and every guardrail check (rule engine, Music21, the chord dictionary, Pydantic).
What is different: the 4-bit base model file is Ollama's `llama3.2:3b` (Q4_K_M GGUF), not bitsandbytes nf4, so the
answers can differ a little from the paper's Colab results. **Report the paper's numbers from the NVIDIA setup only.**

The adapter file `ChordLogic-Local\adapters_gguf\final_model\adapter.gguf` is exactly Run 3's adapter converted with
`to_gguf.py` (checked 2026-11-29: converting `chordlogic_final_lora_best` again gives the same file, SHA-256
`b180bb8f…`). The status bar turns green only when the file matches.

## What you need

- The `ChordlogicXAI` folder with `chordlogic-xai` and `ChordLogic-Local` side by side.
- Ollama with `llama3.2:3b` pulled (`ollama pull llama3.2:3b`). Ollama itself does not need to be running.
- Python 3.12 or newer and Node.js 20 or newer.

## 1. One-time setup

```
cd "C:\Users\jayta\Desktop\Programming\GitaBase\ChordlogicXAI\chordlogic-xai\server"
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd ..
npm install
```

No PyTorch and no CUDA are needed. `requirements.txt` is the small mock-mode list (FastAPI, Uvicorn, Pydantic, Music21).

## 2. Start it (every time)

1. **Back end:** double-click `chordlogic-xai\server\start_llamacpp_model.cmd` and leave its window open.
   It starts llama.cpp's server on port 8081 by itself and stops it when you close the window.
2. **Front end:** in a second terminal:

   ```
   cd "C:\Users\jayta\Desktop\Programming\GitaBase\ChordlogicXAI\chordlogic-xai"
   npm run dev
   ```

   Open http://localhost:3000.
3. The status bar should be green: **"Fine-tuned model online (llama.cpp)"**, on AMD Radeon RX 6600.
   http://localhost:8000/api/health shows `"model": "llamacpp"`, `"fine_tuned": true`, `"adapter_is_run3": true`.

## If something goes wrong

- The back end window says `llama-server stopped`: read `chordlogic-xai\server\data\llama-server.log`.
- "Not found: the base model": run `ollama pull llama3.2:3b`.
- Port 8081 is busy: set `CHORDLOGIC_LLAMA_PORT` to another port before starting.
