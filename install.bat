@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "NOPAUSE="
if /i "%~1"=="-y" set "NOPAUSE=1"

echo ==========================================================
echo  Hellrider - install
echo ==========================================================
echo.

rem ---- locate Python 3.12 or 3.13 via the py launcher ----
set "PY_CMD="
py -3.12 -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY_CMD=py -3.12"
if not defined PY_CMD (
    py -3.13 -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=py -3.13"
)
if not defined PY_CMD if not defined NOPAUSE call :get_python
if not defined PY_CMD (
    echo [ERROR] Neither Python 3.12 nor 3.13 was found via the py launcher.
    echo         Install Python 3.13 ^(64-bit^) from python.org with
    echo         "Add python.exe to PATH" ticked, then re-run install.bat.
    echo         It has to be 3.13 - a newer one, like 3.14, will not do.
    goto :fail
)
echo Using interpreter: %PY_CMD%

rem ---- create / reuse virtual environment ----
if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment in .venv ...
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create the virtual environment.
        goto :fail
    )
) else (
    echo Virtual environment already exists - reusing it.
)

echo Upgrading pip ...
".venv\Scripts\python.exe" -m pip install --upgrade pip wheel --quiet
if errorlevel 1 (
    echo [ERROR] pip upgrade failed. Check your internet connection.
    goto :fail
)

echo Installing dependencies (this can take a few minutes) ...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Dependency installation failed. Scroll up for the pip error.
    goto :fail
)

rem ---- firewall rule for the phone UI (needs admin) ----
net session >nul 2>&1
if not errorlevel 1 (
    netsh advfirewall firewall delete rule name="Hellrider" >nul 2>&1
    netsh advfirewall firewall add rule name="Hellrider" dir=in action=allow protocol=TCP localport=8787 profile=private,domain >nul
    echo [ok] Windows Firewall rule added: inbound TCP 8787, private networks.
) else (
    echo [warn] Not running as administrator - firewall rule NOT added.
    echo        The phone UI needs it. Either right-click install.bat and
    echo        "Run as administrator", or run this once in an elevated prompt:
    echo.
    echo        netsh advfirewall firewall add rule name="Hellrider" dir=in action=allow protocol=TCP localport=8787 profile=private
)

rem ---- a shortcut on the desktop (not for install.bat -y) ----
if defined NOPAUSE goto :check
".venv\Scripts\python.exe" -c "from app import icon; icon.write_files()" >nul 2>&1
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Hellrider.lnk'); $s.TargetPath='%~dp0run.bat'; $s.WorkingDirectory='%~dp0'; $s.WindowStyle=7; if (Test-Path '%~dp0static\icon.ico') { $s.IconLocation='%~dp0static\icon.ico' }; $s.Save()" >nul 2>&1
if not errorlevel 1 echo [ok] Shortcut "Hellrider" made on the desktop.

:check
if exist "tools\check_setup.py" ".venv\Scripts\python.exe" tools\check_setup.py

echo.
echo ==========================================================
echo  Install complete. Start the app with run.bat
echo ==========================================================
if not defined NOPAUSE pause
exit /b 0

:get_python
where winget >nul 2>&1
if errorlevel 1 exit /b 0
echo Python 3.13 is not on this PC. Windows can fetch it from python.org now.
choice /c YN /m "Install Python 3.13"
if errorlevel 2 exit /b 0
winget install -e --id Python.Python.3.13
py -3.13 -c "import sys" >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=py -3.13"
    exit /b 0
)
rem this window does not know about a Python that came after it was opened
for %%p in ("%LOCALAPPDATA%\Programs\Python\Python313\python.exe" "%ProgramFiles%\Python313\python.exe") do if exist %%p set "PY_CMD=%%p"
exit /b 0

:fail
echo.
echo Install did NOT complete.
if not defined NOPAUSE pause
exit /b 1
