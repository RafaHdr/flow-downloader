@echo off
setlocal
cd /d "%~dp0"

set "PY=..\..\yt-downloader\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" "run_servers.py" --restart
if errorlevel 1 pause
