@echo off
chcp 65001 >nul
set PYTHONUTF8=1
set "APP_DIR=%~dp0"
cd /d "%APP_DIR%"

if not exist ".venv\Scripts\python.exe" (
  echo Virtual environment not configured yet. Running setup_windows.bat...
  call "%APP_DIR%setup_windows.bat"
)

if not exist ".venv\Scripts\python.exe" (
  echo Could not find Python in %APP_DIR%.venv
  pause
  exit /b 1
)

".venv\Scripts\python.exe" app.py %*
if errorlevel 1 (
  echo.
  echo Player exited with an error.
  pause
  exit /b 1
)
