@echo off
setlocal
cd /d "%~dp0"
title Hellrider

if not exist ".venv\Scripts\pythonw.exe" (
    echo [ERROR] No virtual environment found. Run install.bat first.
    pause
    exit /b 1
)

rem ---- which port? (data\settings.json, default 8787) ----
set "PORT=8787"
for /f "usebackq delims=" %%p in (`powershell -NoProfile -Command "try { (Get-Content 'data\settings.json' -Raw | ConvertFrom-Json).port } catch { 8787 }"`) do set "PORT=%%p"

rem ---- failsafe: an earlier Hellrider must not keep the port or the devices ----
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\stop.ps1" -Port %PORT%

rem ---- "run.bat --console": visible mode, for debugging a start-up failure.
rem      "--no-tray" needs a console as well: without the tray icon it is the only way to quit.
if /i "%~1"=="--console" goto :console
if /i "%~1"=="--no-tray" goto :console
goto :background

:console
if /i "%~1"=="--console" shift
".venv\Scripts\python.exe" -m app.main --open --root "%~dp0." %1 %2 %3 %4 %5 %6 %7 %8 %9
if errorlevel 1 (
    echo.
    echo Hellrider exited with an error. The log file is logs\hellrider.log
    pause
)
exit /b

:background
rem ---- normal: start without a window. Only the tray icon remains. ----
rem The venv's pythonw.exe is only a launcher, and the one in Python 3.13.0
rem starts the CONSOLE interpreter by mistake (a window appears). So run the
rem real pythonw.exe of the base install and tell it which venv it belongs to,
rem exactly as the launcher itself would (__PYVENV_LAUNCHER__).
set "PYW=.venv\Scripts\pythonw.exe"
for /f "usebackq tokens=1,* delims== " %%a in (".venv\pyvenv.cfg") do (
    if /i "%%a"=="home" if exist "%%b\pythonw.exe" set "PYW=%%b\pythonw.exe"
)
set "__PYVENV_LAUNCHER__=%~dp0.venv\Scripts\pythonw.exe"

echo Starting Hellrider in the background ...
start "" "%PYW%" -m app.main --open --background --root "%~dp0." %*

rem wait until the server answers (up to 30 s), then this window closes itself
powershell -NoProfile -Command "$d=(Get-Date).AddSeconds(30); while ((Get-Date) -lt $d) { try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1', %PORT%); $c.Close(); exit 0 } catch { Start-Sleep -Milliseconds 300 } }; exit 1"
if errorlevel 1 (
    echo.
    echo [ERROR] Hellrider did not start within 30 s. Last lines of logs\hellrider.log:
    echo.
    powershell -NoProfile -Command "if (Test-Path 'logs\hellrider.log') { Get-Content 'logs\hellrider.log' -Tail 25 } else { 'no log file yet' }"
    echo.
    echo For the full error, run:   run.bat --console
    pause
    exit /b 1
)

echo Hellrider is running. Quit it from the tray icon (next to the clock).
echo Logs: Diagnostics in the web UI, or logs\hellrider.log
timeout /t 3 >nul
exit /b 0
