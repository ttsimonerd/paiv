@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if not errorlevel 1 (
    py -3.12 -c "import sys" >nul 2>nul
    if not errorlevel 1 (
        py -3.12 -m paiv setup --pause
        goto done
    )
)

where python >nul 2>nul
if errorlevel 1 (
    echo Python 3.11-3.13 was not found.
    echo Install Python 3.12 from https://www.python.org/downloads/windows/
    echo Tick "Add python.exe to PATH", then run this file again.
    pause
    exit /b 1
)

python -m paiv setup --pause

:done
if errorlevel 1 pause
endlocal
