@echo off
rem Starts FretBot from one window. Add -Mode real (NVIDIA laptop) or -Mode mock (no model). See HOW_TO_RUN.md.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_fretbot.ps1" %*
pause
