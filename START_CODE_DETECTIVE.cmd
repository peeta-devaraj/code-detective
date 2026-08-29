@echo off
setlocal EnableExtensions
title Code Detective Launcher

set "ROOT=%~dp0"
set "ROOT=%ROOT:~0,-1%"
set "APP_URL=http://127.0.0.1:8000"
set "OLLAMA_URL=http://127.0.0.1:11434"
set "LOG_DIR=%ROOT%\logs"

if not exist "%LOG_DIR%" mkdir "%LOG_DIR%" >nul 2>nul

echo.
echo ============================================================
echo  Code Detective startup
echo ============================================================
echo.
echo Project: %ROOT%
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='SilentlyContinue';" ^
  "Get-Process ollama, 'ollama app', llama-server, uvicorn | Stop-Process -Force;" ^
  "$ports = @(11434,8000);" ^
  "foreach ($port in $ports) {" ^
  "  Get-NetTCPConnection -LocalPort $port -State Listen | ForEach-Object {" ^
  "    try { Stop-Process -Id $_.OwningProcess -Force } catch {}" ^
  "  }" ^
  "}"

timeout /t 2 /nobreak >nul

echo Starting Ollama with project flags...
set "OLLAMA_FLASH_ATTENTION=1"
set "OLLAMA_KV_CACHE_TYPE=q8_0"
set "OLLAMA_KEEP_ALIVE=30m"
set "OLLAMA_EXE="
where ollama >nul 2>nul
if not errorlevel 1 set "OLLAMA_EXE=ollama"
if not defined OLLAMA_EXE if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if defined OLLAMA_EXE (
  start "Code Detective Ollama" /min cmd /k call "%OLLAMA_EXE%" serve
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "$shortcut = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Ollama.lnk'; if (Test-Path $shortcut) { Start-Process explorer.exe -ArgumentList ('\"' + $shortcut + '\"') } else { exit 20 }"
)

if errorlevel 20 (
  echo.
  echo Ollama could not be started. Install Ollama or add it to PATH, then run this file again.
  pause
  exit /b 20
)

echo Waiting for Ollama API...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ready=$false;" ^
  "for ($i=0; $i -lt 40; $i++) {" ^
  "  try { Invoke-RestMethod -Uri '%OLLAMA_URL%/api/tags' -TimeoutSec 2 | Out-Null; $ready=$true; break } catch { Start-Sleep -Seconds 1 }" ^
  "}" ^
  "if (-not $ready) { exit 21 }"

if errorlevel 21 (
  echo.
  echo Ollama did not respond on %OLLAMA_URL%.
  echo Check the Ollama window, then run this file again.
  pause
  exit /b 21
)

echo Checking model alias...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$models = (Invoke-RestMethod -Uri '%OLLAMA_URL%/api/tags').models.name;" ^
  "if ($models -notcontains 'code-detective:latest') { exit 22 }"

if errorlevel 22 (
  echo Building missing code-detective model alias...
  ollama create code-detective -f "%ROOT%\Modelfile"
  if errorlevel 1 (
    echo.
    echo Failed to create the code-detective model alias.
    pause
    exit /b 22
  )
)

echo Warming model...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$body = @{ model='code-detective'; prompt='hi'; stream=$false; options=@{ num_ctx=32768; num_predict=1 }; keep_alive='30m' } | ConvertTo-Json -Depth 4;" ^
  "Invoke-RestMethod -Uri '%OLLAMA_URL%/api/generate' -Method Post -Body $body -ContentType 'application/json' -TimeoutSec 120 | Out-Null"

if errorlevel 1 (
  echo.
  echo Model warmup failed. Ollama is running, but the model did not answer.
  pause
  exit /b 23
)

set "PYTHON_EXE=%ROOT%\.venv\Scripts\python.exe"
"%PYTHON_EXE%" -c "import sys" >nul 2>nul
if errorlevel 1 set "PYTHON_EXE=%ROOT%\.venv-codex\Scripts\python.exe"
"%PYTHON_EXE%" -c "import sys" >nul 2>nul
if errorlevel 1 set "PYTHON_EXE=C:\Users\peeta\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
"%PYTHON_EXE%" -c "import sys" >nul 2>nul
if errorlevel 1 (
  echo.
  echo No working Python runtime was found.
  pause
  exit /b 30
)

"%PYTHON_EXE%" -c "import fastapi, uvicorn" >nul 2>nul
if errorlevel 1 (
  echo Preparing local Python environment...
  if not exist "%ROOT%\.venv-codex\Scripts\python.exe" "%PYTHON_EXE%" -m venv "%ROOT%\.venv-codex"
  set "PYTHON_EXE=%ROOT%\.venv-codex\Scripts\python.exe"
  "%PYTHON_EXE%" -m pip install -e "%ROOT%[dev]"
  if errorlevel 1 (
    echo.
    echo Dependency installation failed.
    echo Run this file again after internet access is available, or install the Python dependencies manually.
    pause
    exit /b 31
  )
)

echo Starting Code Detective app server...
start "Code Detective App" /min powershell -NoExit -NoProfile -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath '%ROOT%'; & '%PYTHON_EXE%' -m uvicorn detective.api:app --host 127.0.0.1 --port 8000"

echo Waiting for app health...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ready=$false;" ^
  "for ($i=0; $i -lt 60; $i++) {" ^
  "  try {" ^
  "    $h = Invoke-RestMethod -Uri '%APP_URL%/api/health' -TimeoutSec 4;" ^
  "    if ($h.model_ready -eq $true) { $ready=$true; break }" ^
  "  } catch {}" ^
  "  Start-Sleep -Seconds 1" ^
  "}" ^
  "if (-not $ready) { exit 40 }"

if errorlevel 40 (
  echo.
  echo The app started, but the model health check is not green yet.
  echo Opening the app anyway: %APP_URL%
  start "" "%APP_URL%"
  pause
  exit /b 40
)

echo.
echo Code Detective is ready.
echo Opening %APP_URL%
start "" "%APP_URL%"
echo.
echo You can close this launcher window. Leave the Ollama and app windows open while using the project.
timeout /t 5 /nobreak >nul
exit /b 0
