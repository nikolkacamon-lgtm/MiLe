@echo off
chcp 65001 >nul
set PYTHONUTF8=1
for %%I in ("%~dp0..\..") do set "APP_DIR=%%~fI"
cd /d "%APP_DIR%"

if not exist ".venv\Scripts\python.exe" (
  echo Virtual environment not configured yet. Running setup_windows.bat...
  call "%~dp0setup_windows.bat"
)

if not exist ".venv\Scripts\python.exe" (
  echo Could not find the Python virtual environment ^(.venv^) in the project folder.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -m mile %*
if errorlevel 1 (
  echo.
  echo Player exited with an error.
  pause
  exit /b 1
)
