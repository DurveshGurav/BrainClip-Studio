@echo off
title BrainClip Studio v12
cd /d "%~dp0"
echo ============================================
echo   BRAINCLIP STUDIO v12 - starting...
echo ============================================
echo.

REM --- Find Python (py launcher first, then python) ---
set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY (
  python --version >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo [ERROR] Python not found on this PC.
  echo Install Python 3.10+ from https://www.python.org/downloads/
  echo IMPORTANT: tick "Add python.exe to PATH" during install.
  echo Then double-click START_BRAINCLIP.bat again.
  pause
  exit /b 1
)
echo Python found: %PY%

REM --- Create venv first time ---
if not exist ".venv\Scripts\python.exe" (
  echo First run: creating environment, please wait...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo [ERROR] Could not create environment.
    pause
    exit /b 1
  )
)

REM --- Install requirements first time (marker file) ---
if not exist ".venv\.installed" (
  echo First run: installing packages ^(one time, few minutes^)...
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo [ERROR] Package install failed. Check internet and try again.
    pause
    exit /b 1
  )
  echo done > ".venv\.installed"
)

REM --- ffmpeg check (app also bundles one via imageio-ffmpeg) ---
where ffmpeg >nul 2>&1
if errorlevel 1 (
  echo [NOTE] ffmpeg not in PATH - app will use bundled ffmpeg.
  echo        If clips fail, install: winget install Gyan.FFmpeg
  echo.
)

echo BrainClip Studio ON - browser window will open automatically.
echo Keep this black window open while using. Close app window to stop.
echo.
".venv\Scripts\python.exe" app.py
if errorlevel 1 (
  echo.
  echo [ERROR] BrainClip Studio stopped with an error. Screenshot this window.
  pause
)
