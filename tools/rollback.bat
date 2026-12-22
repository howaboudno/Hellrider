@echo off
setlocal
cd /d "%~dp0.."
title Hellrider - roll back to an earlier version
echo Versions you can go back to (newest last):
echo.
git tag -n1
echo.
set /p V="Type a version (e.g. v1.1) and press Enter, or just Enter to cancel: "
if "%V%"=="" exit /b 0
git rev-parse -q --verify "refs/tags/%V%" >nul 2>&1
if errorlevel 1 (
    echo No such version: %V%
    pause
    exit /b 1
)
rem Your voices, sounds, scenes and settings live in data\ and are NOT touched.
git checkout -q "%V%" -- app static tools docs run.bat install.bat requirements.txt tests README.md
if errorlevel 1 (
    echo Rollback failed. Nothing was changed.
    pause
    exit /b 1
)
echo.
echo Program files are now at %V%. Starting Hellrider ...
call run.bat
