@echo off
rem Starts FretBot as the evaluated version: exactly the rules of the paper's tests, without the changes of 2026-12-05.
rem start_fretbot.cmd starts version 2 (the default). See docs\RUN_ON_RTX5050.md.
set CHORDLOGIC_V2=0
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_fretbot.ps1" %*
pause
