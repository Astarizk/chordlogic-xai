@echo off
rem ChordLogic-XAI back end with the fine-tuned model (real mode). Double-click it, or run it in a terminal.
rem   NVIDIA GPU: the model runs in 4-bit on the GPU (the paper's setup).
rem   No NVIDIA GPU (for example an AMD laptop): the model runs on the CPU; slower, about 7 GB of memory.
rem The first start downloads the base model (about 6.4 GB, public, no token). See HOW_TO_RUN.md.
setlocal

rem ---- Edit these lines if your folders are elsewhere ------------------------------------------------------------
rem The Run 3 adapter folder (default: the research project next to this repository, as in the team's Gitabase folder)
if not defined CHORDLOGIC_ADAPTER_DIR set "CHORDLOGIC_ADAPTER_DIR=%~dp0..\..\ChordLogic DataPrePro & Model\MODEL\Results\retrain_2026-11-02\chordlogic_final_lora_best"
rem The Python of the virtual environment made in HOW_TO_RUN.md step 3
if not defined CHORDLOGIC_PYTHON set "CHORDLOGIC_PYTHON=%~dp0.venv\Scripts\python.exe"
rem Optional: put the 6.4 GB base-model download on another drive (remove "rem" and change the path)
rem set "HF_HOME=D:\hf"
rem Optional: force the CPU even when there is an NVIDIA GPU (auto, cuda or cpu)
rem set "CHORDLOGIC_DEVICE=cpu"
rem -----------------------------------------------------------------------------------------------------------------

set "CHORDLOGIC_MODEL_MODE=real"

if not exist "%CHORDLOGIC_PYTHON%" (
  echo Python not found: "%CHORDLOGIC_PYTHON%"
  echo Make the virtual environment first: HOW_TO_RUN.md, step 3.
  pause
  exit /b 1
)
if not exist "%CHORDLOGIC_ADAPTER_DIR%\adapter_model.safetensors" (
  echo Adapter not found: "%CHORDLOGIC_ADAPTER_DIR%"
  echo Set CHORDLOGIC_ADAPTER_DIR at the top of this file to the chordlogic_final_lora_best folder.
  pause
  exit /b 1
)

echo Adapter: "%CHORDLOGIC_ADAPTER_DIR%"
echo Starting the back end on http://localhost:8000 (loading the model takes from 30 seconds to a few minutes)...
"%CHORDLOGIC_PYTHON%" -m uvicorn app:app --app-dir "%~dp0." --port 8000
echo The back end stopped.
pause
