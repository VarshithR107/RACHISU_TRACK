@echo off
REM Double-click this, or run it from a terminal. Any arguments are passed
REM straight through to cpwd_run.py, so RUN.cmd --tender 22126 works too.
cd /d "%~dp0"
python cpwd_run.py %*
if errorlevel 1 (
  echo.
  echo The self-test did not pass. Nothing was opened.
)
echo.
pause
