@echo off
REM NetWatch.bat - start NetWatch on Windows without building the exe.
REM Double-click it; Windows asks for Administrator rights (needed for packet capture).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Create it once in this folder:
    echo   python -m venv .venv
    echo   .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)
".venv\Scripts\python.exe" launcher.py
