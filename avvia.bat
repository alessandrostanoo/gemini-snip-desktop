@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_SCRIPT=%~dp0gemini_snip.py"
set "LOG_DIR=%~dp0logs"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

:: Termina istanze precedenti per evitare conflitti o lock bloccati
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe'\" | Where-Object { $_.CommandLine -like '*gemini_snip.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; Start-Sleep -Milliseconds 300"

:: Rimuovi eventuale file di lock residuo
if exist "%~dp0.gemini_snip.lock" del /f /q "%~dp0.gemini_snip.lock" >nul 2>&1

:: Avvia pythonw
if exist "%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe" (
    start "" "%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe" "%PYTHON_SCRIPT%" %*
) else (
    start "" pythonw "%PYTHON_SCRIPT%" %*
)
exit /b 0
