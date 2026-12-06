@echo off
chcp 65001 >nul
setlocal
set PYTHONUTF8=1
set "INTERACTIVE=1"
if /i "%~1"=="--non-interactive" set "INTERACTIVE="
for %%I in ("%~dp0..\..") do set "APP_DIR=%%~fI"
cd /d "%APP_DIR%"

echo === Installing MiLe dependencies (Windows) ===

rem --- Python 3.11+ ---
set "PY="
py -3.12 --version >nul 2>&1 && set "PY=py -3.12"
if not defined PY ( py -3.11 --version >nul 2>&1 && set "PY=py -3.11" )
if not defined PY ( py -3.13 --version >nul 2>&1 && set "PY=py -3.13" )
if not defined PY (
  echo Python 3.11+ not found. Installing Python 3.12 via winget...
  winget install -e --id Python.Python.3.12
  if errorlevel 1 goto failed
  echo.
  echo Python installed. Close this window and run setup_windows.bat again.
  if defined INTERACTIVE pause
  exit /b 1
)
echo -^> Using: %PY%

rem --- yt-dlp and ffmpeg (needed for online search and MP3 export) ---
where yt-dlp >nul 2>&1 || winget install -e --id yt-dlp.yt-dlp
where ffmpeg >nul 2>&1 || winget install -e --id Gyan.FFmpeg

rem --- venv + Python packages ---
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed

rem --- libmpv check ---
set "MPVDLL="
for %%F in (mpv-2.dll libmpv-2.dll mpv-1.dll libmpv-1.dll) do (
  if exist "%APP_DIR%\%%F" set "MPVDLL=%%F"
  if exist "%APP_DIR%\mpv\%%F" set "MPVDLL=mpv\%%F"
)
if not defined MPVDLL (
  echo.
  echo !!! libmpv DLL not found !!!
  echo Download "mpv-dev-x86_64-*.7z" from https://sourceforge.net/projects/mpv-player-windows/files/libmpv/
  echo and copy libmpv-2.dll ^(or mpv-2.dll^) into the project folder
  echo or into its "mpv" subfolder.
)

echo -^> Checking the environment...
".venv\Scripts\python.exe" -m mile --doctor
if errorlevel 1 goto failed

if exist tests (
  echo -^> Running tests...
  ".venv\Scripts\python.exe" -m unittest discover -s tests -v
  if errorlevel 1 goto failed
)

echo.
echo Done. Launch with scripts\windows\MiLe.bat
echo If yt-dlp or ffmpeg were just installed and the check above could not find them,
echo close this window and open a new terminal so that PATH is refreshed.
if defined INTERACTIVE pause
exit /b 0

:failed
echo.
echo Setup failed. See the messages above for details.
if defined INTERACTIVE pause
exit /b 1
