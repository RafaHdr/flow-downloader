@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Ambiente virtual .venv nao encontrado.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" "build_portable.py"
if errorlevel 1 (
    echo Erro ao compilar pacote portatil.
    pause
    exit /b 1
)

echo.
echo Sucesso! Pasta portatil gerada em: dist\TikFlow
pause
