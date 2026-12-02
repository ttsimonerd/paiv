@echo off
setlocal
cd /d "%~dp0"

if not exist "%~dp0paiv.exe" (
    echo paiv.exe was not found next to this script.
    echo Extract the whole zip and run this file from that folder.
    pause
    exit /b 1
)

"%~dp0paiv.exe" setup --pause
if errorlevel 1 (
    echo.
    echo Setup failed. Run "Diagnose paiv.bat" and check the log path above.
    pause
)
endlocal
