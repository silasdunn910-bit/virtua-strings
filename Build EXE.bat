@echo off
cd /d "%~dp0"
title Virtua Strings - build
if not exist ".venv\Scripts\python.exe" (
  echo Run Install.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install "pyinstaller>=6.10,<7" || goto :fail
".venv\Scripts\python.exe" tools\build_exe.py || goto :fail
echo.
echo   Done! The app is in dist\VirtuaStrings and the zip is in dist.
pause
exit /b 0
:fail
echo.
echo   Build failed - see the messages above.
pause
exit /b 1
