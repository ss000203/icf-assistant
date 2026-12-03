@echo off
setlocal
cd /d "%~dp0"
echo Open http://127.0.0.1:8765 in your browser. Press Ctrl+C to stop.
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -X utf8 app.py
) else (
  python -X utf8 app.py
)
if errorlevel 1 pause
