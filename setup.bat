@echo off
title Karachi Emergency AI - Setup
cd /d "%~dp0"
echo ==============================================
echo    KARACHI EMERGENCY AI  -  one-time setup
echo ==============================================
echo.

set PY=python
where py >nul 2>nul && set PY=py

if not exist .venv\Scripts\python.exe (
  echo [1/4] Creating Python virtual environment ...
  %PY% -m venv .venv || goto :error
) else (
  echo [1/4] Virtual environment already exists
)

echo [2/4] Installing Python packages ...
.venv\Scripts\python.exe -m pip install --upgrade pip --quiet
.venv\Scripts\python.exe -m pip install -r requirements.txt --quiet || goto :error

if not exist data\karachi_roads.npz (
  echo [3/4] Downloading the Karachi road network from OpenStreetMap.
  echo       This happens only once and can take 5-30 minutes ...
  .venv\Scripts\python.exe scripts\build_road_graph.py || goto :error
) else (
  echo [3/4] Karachi road network already downloaded
)

echo [4/4] Setting up the PostgreSQL database ...
echo       Enter the password you chose when you installed PostgreSQL.
.venv\Scripts\python.exe scripts\setup_database.py || goto :error

echo.
echo ==============================================
echo   Setup complete!  Now double-click run.bat
echo ==============================================
pause
exit /b 0

:error
echo.
echo Setup stopped because of the error above.
pause
exit /b 1
