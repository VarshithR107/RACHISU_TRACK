@echo off
REM Starts both servers, hidden, and opens them.
REM   4000  tender tracker dashboard (Express + SQLite, has a Refresh button
REM         that re-runs the Playwright scraper)
REM   8000  dossier browser: index + per-tender pages, drawings thumbnail grid
REM         with the click-to-zoom lightbox (images under dossiers/sheets/)
cd /d "%~dp0"

start "" /b cmd /c "cd /d "%~dp0cpwd-tender-tracker" && node server\server.js > "%TEMP%\tracker.log" 2>&1"
start "" /b cmd /c "python -m http.server 8000 --bind 127.0.0.1 --directory "%~dp0cpwd_output" > "%TEMP%\dossiers.log" 2>&1"

echo   dashboard : http://localhost:4000/
echo   dossiers  : http://127.0.0.1:8000/dossiers/
start "" "http://localhost:4000/"
start "" "http://127.0.0.1:8000/dossiers/"
