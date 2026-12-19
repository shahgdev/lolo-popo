@echo off
REM One-click launcher for Liv Copilot. Opens http://127.0.0.1:8000 in your browser.
cd /d "%~dp0"
set "PY=%USERPROFILE%\.venvs\bogo-liv-agent\Scripts\python.exe"
if not exist "%PY%" set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Setting up Python environment for the first time...
  python -m venv .venv || goto :fail
  set "PY=.venv\Scripts\python.exe"
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
)
if not exist ".env" (
  echo No .env file found. Copy .env.example to .env and paste your GEMINI_API_KEY.
  pause
  exit /b 1
)
if not exist "samples\bill_valid.png" "%PY%" scripts\make_sample_bills.py
start "" http://127.0.0.1:8000
"%PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
goto :eof
:fail
echo Setup failed. Check your internet connection and try again.
pause
