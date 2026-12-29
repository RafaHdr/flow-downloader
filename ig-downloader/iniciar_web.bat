@echo off
setlocal
cd /d "%~dp0"

echo Iniciando servidor InstaFlow Web/PWA na porta 8766...
echo.

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "server.py"
) else (
    python "server.py"
)
if errorlevel 1 pause
