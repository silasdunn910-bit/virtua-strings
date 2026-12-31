@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Not installed yet - running Install.bat first...
  call Install.bat || exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0main.py"
