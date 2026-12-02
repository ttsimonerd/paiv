@echo off
setlocal
cd /d "%~dp0"

if not exist "%~dp0paiv.exe" (
    echo paiv.exe was not found next to this script.
    echo Extract the whole zip and run this file from that folder.
    pause
    exit /b 1
)

echo Running paiv doctor...
echo.
"%~dp0paiv.exe" doctor
echo.
echo Log file: %LOCALAPPDATA%\paiv\logs\paiv.log
pause
endlocal
