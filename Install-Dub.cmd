@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-desktop.ps1"
if errorlevel 1 (
    echo.
    echo Setup did not finish. Read the message above, then retry.
    pause
)
