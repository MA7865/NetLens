@echo off
REM build_windows.bat - builds NetWatch.exe from launcher.py (run once, from this folder).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Create the virtual environment first: python -m venv .venv
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pyinstaller || goto :fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --onefile --console --uac-admin --name NetWatch launcher.py || goto :fail
copy /y dist\NetWatch.exe NetWatch.exe >nul || goto :fail
echo.
echo Built NetWatch.exe in %CD%. Keep it in this folder, next to app.py and .venv.
pause
exit /b 0
:fail
echo Build failed. Read the messages above.
pause
exit /b 1
