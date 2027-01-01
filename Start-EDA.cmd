@echo off
setlocal
cd /d "%~dp0"
if not exist ".local\desktop\tmp" mkdir ".local\desktop\tmp"
set "TEMP=%CD%\.local\desktop\tmp"
set "TMP=%TEMP%"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONPATH="
if exist ".local\desktop\runtime\python.exe" (
    ".local\desktop\runtime\python.exe" -I -B -X utf8 src\eda_desktop.py
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -I -B -X utf8 src\eda_desktop.py
) else (
    where py.exe >nul 2>nul
    if errorlevel 1 (
        python -I -B -X utf8 src\eda_desktop.py
    ) else (
        py -3 -I -B -X utf8 src\eda_desktop.py
    )
)
if errorlevel 1 (
    echo Please install Python 3.11+ with Tcl/Tk and check docs.
    pause
    exit /b 1
)
