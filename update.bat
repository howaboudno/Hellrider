@echo off
title Hellrider - update
if not exist "%~dp0tools\update.ps1" (
    echo.
    echo  This zip has not been unzipped yet.
    echo  Right-click it, choose Extract All, then run update.bat from the new folder.
    echo.
    pause
    exit /b 1
)
rem one line, because the update may replace this very file while it runs
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\update.ps1" "%~1" & exit /b
