@echo off
rem Double-click this file to start (Windows).
cd /d "%~dp0"
set "RUN="
py -3 -c "" >nul 2>nul && set "RUN=py -3"
if not defined RUN python -c "" >nul 2>nul && set "RUN=python"
if not defined RUN (
  echo Python is not installed yet.
  echo.
  echo 1. Get it from https://www.python.org/downloads/
  echo 2. In its installer, tick "Add python.exe to PATH".
  echo 3. Double-click this file again.
  echo.
  pause
  exit /b 1
)
%RUN% start.py %*
if errorlevel 1 pause
