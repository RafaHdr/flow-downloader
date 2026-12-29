@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================================
echo   FlowDownloader Suite - Instalador Completo (YT / IG / TT)
echo ============================================================
echo.

set "PY_CMD="
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 --version >nul 2>nul
    if !errorlevel!==0 set "PY_CMD=py -3"
)
if not defined PY_CMD (
    where python >nul 2>nul
    if %errorlevel%==0 set "PY_CMD=python"
)

if not defined PY_CMD (
    echo [ERRO] Python 3.10+ nao encontrado no PATH.
    echo Baixe em https://www.python.org/downloads/ (marque "Add Python to PATH"^)
    echo ou tente instalar via winget:
    echo   winget install -e --id Python.Python.3.12
    pause
    exit /b 1
)

echo [1/5] Python detectado: %PY_CMD%
%PY_CMD% --version
echo.

echo [2/5] Verificando FFmpeg e Node.js...
where ffmpeg >nul 2>nul
if %errorlevel% neq 0 (
    echo [aviso] FFmpeg nao encontrado. Tentando instalar via winget...
    where winget >nul 2>nul
    if !errorlevel!==0 (
        winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
    ) else (
        echo [aviso] winget indisponivel. Instale o FFmpeg manualmente para usar MP3/4K.
    )
) else (
    echo   OK: FFmpeg encontrado.
)

where node >nul 2>nul
if %errorlevel% neq 0 (
    where deno >nul 2>nul
    if !errorlevel! neq 0 (
        echo [aviso] Node.js/Deno nao encontrado ^(necessario para YouTube^). Tentando instalar Node LTS via winget...
        where winget >nul 2>nul
        if !errorlevel!==0 (
            winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements
        )
    )
) else (
    echo   OK: Node.js encontrado.
)
echo.

echo [3/5] Criando ambientes virtuais (.venv^) e instalando dependencias...
for %%D in (yt-downloader ig-downloader tt-downloader) do (
    if exist "%%D\requirements.txt" (
        echo --- Configurando %%D ---
        if not exist "%%D\.venv\Scripts\python.exe" (
            %PY_CMD% -m venv "%%D\.venv"
            if !errorlevel! neq 0 (
                echo [ERRO] Falha ao criar .venv em %%D
                pause
                exit /b 1
            )
        )
        "%%D\.venv\Scripts\python.exe" -m pip install --upgrade pip -q
        "%%D\.venv\Scripts\python.exe" -m pip install -r "%%D\requirements.txt"
        if !errorlevel! neq 0 (
            echo [ERRO] Falha ao instalar dependencias em %%D
            pause
            exit /b 1
        )
    )
)
echo.

echo [4/5] Configurando inicializacao automatica dos servidores no Windows...
set "PYW=%~dp0yt-downloader\.venv\Scripts\pythonw.exe"
set "SUP=%~dp0flow-extension\launcher\run_servers.py"
set "WDIR=%~dp0flow-extension\launcher"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$a = New-ScheduledTaskAction -Execute '%PYW%' -Argument '\"%SUP%\" --restart' -WorkingDirectory '%WDIR%'; ^
   $t = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME; ^
   $s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew; ^
   Register-ScheduledTask -TaskName 'FlowDownloaderServers' -Action $a -Trigger $t -Settings $s -Force | Out-Null"
if %errorlevel%==0 (
    echo   OK: Tarefa FlowDownloaderServers registrada para iniciar automaticamente ao ligar o Windows.
) else (
    echo   [aviso] Nao foi possivel registrar tarefa agendada; use INICIAR_OCULTO.vbs quando quiser rodar.
)
echo.

echo [5/5] Iniciando servidores agora...
wscript "%~dp0INICIAR_OCULTO.vbs"

echo.
echo ============================================================
echo   INSTALACAO CONCLUIDA!
echo ============================================================
echo.
echo Agora no Chrome ou Edge:
echo   1. Abra chrome://extensions (ou edge://extensions^)
echo   2. Ative "Modo do desenvolvedor"
echo   3. Clique em "Carregar sem compactacao"
echo   4. Escolha a pasta: %~dp0flow-extension
echo.
echo Os servidores TubeFlow (:8765^), InstaFlow (:8766^) e TikFlow (:8767^)
echo ja foram iniciados em segundo plano!
echo.
pause
