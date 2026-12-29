@echo off
setlocal
cd /d "%~dp0"

set "PY=..\..\yt-downloader\.venv\Scripts\python.exe"
if not exist "%PY%" (
    if exist "..\..\INSTALAR.bat" (
        echo [aviso] Ambiente Python ainda nao configurado. Executando INSTALAR.bat primeiro...
        call "..\..\INSTALAR.bat"
        exit /b %errorlevel%
    )
    set "PY=python"
)

"%PY%" -u "run_servers.py" --restart
if errorlevel 1 (
    echo.
    echo [ERRO] Falha ao iniciar os servidores locais. Verifique servers.log abaixo:
    if exist "servers.log" powershell -NoProfile -Command "Get-Content 'servers.log' -Tail 25"
    pause
)
