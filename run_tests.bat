@echo off
cd /d "%~dp0"

if exist "%~dp0.venv\Scripts\python.exe" goto run
echo Virtual environment not found. Run start.bat first.
pause
exit /b 1

:run
"%~dp0.venv\Scripts\python.exe" -m unittest discover -s "%~dp0tests" -t "%~dp0" -p "test_*.py" -v
pause