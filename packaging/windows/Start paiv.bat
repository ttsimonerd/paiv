@echo off
setlocal
cd /d "%~dp0"

if not exist "%~dp0paivw.exe" (
    echo paivw.exe was not found next to this script.
    echo Extract the whole zip and run this file from that folder.
    pause
    exit /b 1
)

if not exist "%APPDATA%\paiv\config.json" (
    call "%~dp0Setup paiv.bat"
    if errorlevel 1 exit /b 1
)

start "" "%~dp0paivw.exe"
endlocal
