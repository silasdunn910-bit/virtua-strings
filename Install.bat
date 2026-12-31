@echo off
setlocal
cd /d "%~dp0"
title Virtua Strings - setup
echo.
echo   ===  Virtua Strings setup  ===
echo.
set "PY="
for %%V in (3.12 3.11 3.13 3.10) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; raise SystemExit(0 if (3,10)<=sys.version_info[:2]<=(3,13) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo   Python 3.10 - 3.13 was not found.
  echo   Install Python 3.12 from https://www.python.org/downloads/  ^(tick "Add python.exe to PATH"^)
  echo   then run Install.bat again.
  pause
  exit /b 1
)
echo   Using: %PY%
if not exist ".venv\Scripts\python.exe" (
  echo   Creating virtual environment...
  %PY% -m venv .venv || goto :fail
)
echo   Installing packages ^(first time takes a few minutes^)...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
echo.
echo   Downloading tracking models...
".venv\Scripts\python.exe" -m aether.models || echo   ^(model download will be retried when the app starts^)
echo.
echo   Creating desktop shortcut...
".venv\Scripts\python.exe" tools\make_shortcut.py
echo.
echo   Done!  Launch Virtua Strings from the desktop shortcut or "Virtua Strings.bat"
echo.
pause
exit /b 0
:fail
echo.
echo   Setup failed - see the messages above.
pause
exit /b 1
