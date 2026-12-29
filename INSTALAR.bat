@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================================
echo   FlowDownloader Suite - Instalador Automatico (YT / IG / TT)
echo ============================================================
echo.

call :FindPython
if not defined PY_EXE (
    echo [aviso] Python 3.10+ nao encontrado. Tentando instalar via winget...
    where winget >nul 2>nul
    if !errorlevel!==0 (
        winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
        call :ReloadPath
        call :FindPython
    )
)

if not defined PY_EXE (
    echo.
    echo [ERRO] Nao foi possivel localizar ou instalar Python 3.10+.
    echo Baixe em https://www.python.org/downloads/
    echo IMPORTANTE: marque a opcao "Add python.exe to PATH" durante a instalacao
    echo e depois execute este INSTALAR.bat novamente.
    pause
    exit /b 1
)

echo [1/5] Python pronto: "%PY_EXE%" %PY_ARGS%
"%PY_EXE%" %PY_ARGS% --version
echo.

echo [2/5] Verificando FFmpeg e Node.js...
where ffmpeg >nul 2>nul
if %errorlevel% neq 0 (
    echo [aviso] FFmpeg nao encontrado. Instalando via winget...
    where winget >nul 2>nul
    if !errorlevel!==0 (
        winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
        call :ReloadPath
    ) else (
        echo [aviso] winget indisponivel. Instale o FFmpeg manualmente para MP3/4K.
    )
)
where ffmpeg >nul 2>nul
if %errorlevel%==0 (echo   OK: FFmpeg pronto.) else (echo   [aviso] FFmpeg ainda nao detectado no PATH.)

where node >nul 2>nul
if %errorlevel% neq 0 (
    where deno >nul 2>nul
    if !errorlevel! neq 0 (
        echo [aviso] Node.js nao encontrado ^(necessario para YouTube^). Instalando via winget...
        where winget >nul 2>nul
        if !errorlevel!==0 (
            winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements
            call :ReloadPath
        )
    )
)
where node >nul 2>nul
if %errorlevel%==0 (echo   OK: Node.js pronto.) else (
    where deno >nul 2>nul
    if %errorlevel%==0 (echo   OK: Deno pronto.) else (echo   [aviso] Node.js/Deno nao detectado ainda.)
)
echo.

echo [3/5] Criando ambientes virtuais (.venv^) e instalando pacotes...
for %%D in (yt-downloader ig-downloader tt-downloader) do (
    if exist "%%D\requirements.txt" (
        echo --- Configurando %%D ---
        if not exist "%%D\.venv\Scripts\python.exe" (
            "%PY_EXE%" %PY_ARGS% -m venv "%%D\.venv"
            if !errorlevel! neq 0 (
                echo [ERRO] Falha ao criar .venv em %%D
                pause
                exit /b 1
            )
        )
        "%%D\.venv\Scripts\python.exe" -m pip install --upgrade pip -q
        "%%D\.venv\Scripts\python.exe" -m pip install --no-warn-script-location -r "%%D\requirements.txt"
        if !errorlevel! neq 0 (
            echo [ERRO] Falha ao instalar dependencias em %%D
            pause
            exit /b 1
        )
        "%%D\.venv\Scripts\python.exe" -c "import yt_dlp, fastapi, uvicorn, PIL" >nul 2>nul
        if !errorlevel! neq 0 (
            echo [ERRO] Validacao de modulos falhou em %%D
            pause
            exit /b 1
        )
        echo   OK: %%D pronto.
    )
)
echo.

echo [4/5] Configurando inicializacao automatica com o Windows...
set "STARTUP_VBS=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\FlowDownloader.vbs"
set "_FD_OCULTO=%~dp0INICIAR_OCULTO.vbs"
set "_FD_PYW=%~dp0yt-downloader\.venv\Scripts\pythonw.exe"
set "_FD_SUP=%~dp0flow-extension\launcher\run_servers.py"
set "_FD_WDIR=%~dp0flow-extension\launcher"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$vbs = 'Set shell = CreateObject(\"WScript.Shell\")' + [Environment]::NewLine + 'shell.Run \"wscript \"\"' + $env:_FD_OCULTO + '\"\"\", 0, False' + [Environment]::NewLine; ^
   [System.IO.File]::WriteAllText($env:STARTUP_VBS, $vbs, [System.Text.Encoding]::ASCII); ^
   Write-Host '  OK: Atalho criado em Inicializacao do Windows.'; ^
   try { $a = New-ScheduledTaskAction -Execute $env:_FD_PYW -Argument ('\"' + $env:_FD_SUP + '\" --restart') -WorkingDirectory $env:_FD_WDIR; ^
   $t = New-ScheduledTaskTrigger -AtLogOn; ^
   $s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew; ^
   Register-ScheduledTask -TaskName 'FlowDownloaderServers' -Action $a -Trigger $t -Settings $s -Force | Out-Null; ^
   Write-Host '  OK: Tarefa agendada FlowDownloaderServers registrada.' } catch { }"
echo.

echo [5/5] Iniciando e testando os 3 servidores locais...
wscript "%~dp0INICIAR_OCULTO.vbs"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ports = @(8765, 8766, 8767); $deadline = (Get-Date).AddSeconds(22); $status = @{}; ^
   while ((Get-Date) -lt $deadline -and $status.Count -lt 3) { ^
     foreach ($p in $ports) { ^
       if (-not $status.ContainsKey($p)) { ^
         try { $r = Invoke-RestMethod -Uri ('http://127.0.0.1:' + $p + '/api/health') -TimeoutSec 2; $status[$p] = $r.app_name } catch {} ^
       } ^
     } ^
     if ($status.Count -lt 3) { Start-Sleep -Milliseconds 600 } ^
   }; ^
   foreach ($p in $ports) { ^
     if ($status.ContainsKey($p)) { Write-Host ('  ONLINE porta ' + $p + ' -> ' + $status[$p]) -ForegroundColor Green } ^
     else { Write-Host ('  OFFLINE porta ' + $p) -ForegroundColor Red } ^
   }; ^
   if ($status.Count -lt 3) { ^
     $log = Join-Path $env:_FD_WDIR 'servers.log'; ^
     if (Test-Path $log) { Write-Host '--- Ultimas linhas de servers.log ---'; Get-Content $log -Tail 25 }; ^
     exit 1 ^
   }"

if %errorlevel% neq 0 (
    echo.
    echo [AVISO] Algum servidor nao respondeu ainda. Tente executar INICIAR_SERVIDORES.bat para diagnosticar.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   TUDO PRONTO E OS 3 SERVIDORES ESTAO ONLINE!
echo ============================================================
echo.
echo Agora no Chrome ou Edge:
echo   1. Abra chrome://extensions (ou edge://extensions^)
echo   2. Ative "Modo do desenvolvedor" (canto superior direito^)
echo   3. Clique em "Carregar sem compactacao"
echo   4. Selecione esta pasta: %~dp0flow-extension
echo.
echo Se os botoes ja estavam abertos em uma aba, de F5 na aba e pode baixar!
echo.
pause
exit /b 0

:ReloadPath
for /f "delims=" %%P in ('powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')"') do set "PATH=%%P;%PATH%"
exit /b 0

:FindPython
set "PY_EXE="
set "PY_ARGS="

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -c "import sys, venv; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
    if !errorlevel!==0 (
        set "PY_EXE=py"
        set "PY_ARGS=-3"
        exit /b 0
    )
)

for /f "delims=" %%P in ('where python 2^>nul') do (
    echo "%%P" | findstr /I "WindowsApps" >nul
    if errorlevel 1 (
        "%%P" -c "import sys, venv; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
        if !errorlevel!==0 (
            set "PY_EXE=%%P"
            set "PY_ARGS="
            exit /b 0
        )
    )
)

for %%V in (313 312 311 310) do (
    for %%R in ("%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" "C:\Python%%V\python.exe" "%ProgramFiles%\Python%%V\python.exe") do (
        if exist %%R (
            %%R -c "import sys, venv; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
            if !errorlevel!==0 (
                set "PY_EXE=%%~R"
                set "PY_ARGS="
                exit /b 0
            )
        )
    )
)
exit /b 0
