@echo off
setlocal
cd /d "%~dp0"

echo Iniciando servidor TikFlow Web/PWA na porta 8767...
echo.

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "server.py"
) else (
    python "server.py"
)
if errorlevel 1 pause
