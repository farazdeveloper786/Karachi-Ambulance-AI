@echo off
title Karachi Emergency AI - server
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Please run setup.bat first.
  pause
  exit /b 1
)
echo Starting Karachi Emergency AI ...
echo The browser opens automatically at http://localhost:8000
echo Keep this window open. Press Ctrl+C to stop the server.
echo.
start "" /min cmd /c "timeout /t 9 /nobreak >nul & start http://localhost:8000"
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
pause
