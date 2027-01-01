@echo off
setlocal
cd /d "%~dp0"
if not exist ".local\desktop\tmp" mkdir ".local\desktop\tmp"
set "TEMP=%CD%\.local\desktop\tmp"
set "TMP=%TEMP%"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONPATH="
echo Preparing Windows Studio. Downloads the verified WebView2 SDK from NuGet if missing.
if exist ".local\desktop\runtime\python.exe" (
    ".local\desktop\runtime\python.exe" -I -B -X utf8 src\build_studio.py --download
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -I -B -X utf8 src\build_studio.py --download
) else (
    where py.exe >nul 2>nul
    if errorlevel 1 (
        python -I -B -X utf8 src\build_studio.py --download
    ) else (
        py -3 -I -B -X utf8 src\build_studio.py --download
    )
)
if errorlevel 1 (
    echo Unable to prepare Studio. Start-EDA.cmd can still launch the classic UI.
    pause
    exit /b 1
)
call Start-EDA.cmd
