@echo off
setlocal
cd /d "%~dp0"

echo Iniciando servidor TubeFlow Web/PWA na porta 8765...
echo Abra no celular Android ou outro PC usando o IP exibido ou http://localhost:8765
echo.

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "server.py"
) else (
    python "server.py"
)
if errorlevel 1 pause
