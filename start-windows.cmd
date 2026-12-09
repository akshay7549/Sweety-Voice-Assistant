@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Run setup-windows.ps1 first.
  pause
  exit /b 1
)
start "Sweety Assistant" ".venv\Scripts\pythonw.exe" "windows\main.py"
