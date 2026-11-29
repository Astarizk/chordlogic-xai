@echo off
rem ChordLogic-XAI back end with the fine-tuned model through llama.cpp: for a PC without an NVIDIA GPU (the AMD RX 6600
rem desktop). Double-click it, or run it in a terminal. It starts llama.cpp's server by itself. See HOW_TO_RUN_AMD.md.
setlocal

rem ---- Edit these lines if your folders are elsewhere ------------------------------------------------------------
rem The ChordLogic-Local folder (llama.cpp and the adapter in llama.cpp format), next to chordlogic-xai by default
if not defined CHORDLOGIC_LOCAL set "CHORDLOGIC_LOCAL=%~dp0..\..\ChordLogic-Local"
rem The Python of the virtual environment made in HOW_TO_RUN_AMD.md
if not defined CHORDLOGIC_PYTHON set "CHORDLOGIC_PYTHON=%~dp0.venv\Scripts\python.exe"
rem -----------------------------------------------------------------------------------------------------------------

set "CHORDLOGIC_MODEL_MODE=llamacpp"
set "CHORDLOGIC_LLAMA_DIR=%CHORDLOGIC_LOCAL%\llama.cpp"
set "CHORDLOGIC_LLAMA_ADAPTER_GGUF=%CHORDLOGIC_LOCAL%\adapters_gguf\final_model\adapter.gguf"

if not exist "%CHORDLOGIC_PYTHON%" (
  echo Python not found: "%CHORDLOGIC_PYTHON%"
  echo Make the virtual environment first: HOW_TO_RUN_AMD.md, step 1.
  pause
  exit /b 1
)
if not exist "%CHORDLOGIC_LLAMA_DIR%\llama-server.exe" (
  echo llama.cpp not found: "%CHORDLOGIC_LLAMA_DIR%"
  echo Set CHORDLOGIC_LOCAL at the top of this file to the ChordLogic-Local folder.
  pause
  exit /b 1
)

echo Starting the back end on http://localhost:8000 with llama.cpp (the model loads in about 10 to 30 seconds)...
"%CHORDLOGIC_PYTHON%" -m uvicorn app:app --app-dir "%~dp0." --port 8000
echo The back end stopped.
pause
