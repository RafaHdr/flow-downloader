@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "app.py"
    exit /b 0
)

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "app.py"
    if errorlevel 1 pause
    exit /b %errorlevel%
)

python "app.py"
if errorlevel 1 pause
