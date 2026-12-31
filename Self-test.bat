@echo off
cd /d "%~dp0"
echo Running a 10 second pipeline test on webcam 0 (move your hands in front of the camera)...
".venv\Scripts\python.exe" tools\selftest.py --seconds 10 --preset "Strings"
echo.
echo Contact sheet saved in the captures folder.
pause
