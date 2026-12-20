@echo off
setlocal
cd /d "%~dp0"
title Sales BI Dashboard

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "" >nul 2>&1 && goto ready
    echo The .venv folder does not work on this computer. Delete it and run start.bat again.
    pause
    exit /b 1
)

set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1 && set "PY=python"
if not defined PY (
    echo Python 3.12 or newer is needed. Install it from https://www.python.org/downloads/
    echo During setup, tick "Add python.exe to PATH". Then run start.bat again.
    pause
    exit /b 1
)
echo First start: preparing the app. This needs internet and takes a few minutes.
%PY% -m venv .venv || goto failed

:ready
if not exist ".venv\installed.txt" (
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto failed
    echo ok> ".venv\installed.txt"
)
echo Starting the dashboard. Keep this window open while you use it. Press Ctrl+C to stop.
".venv\Scripts\python.exe" -m streamlit run app.py %*
exit /b

:failed
echo Setup did not finish. Check the internet connection and the message above, then run start.bat again.
pause
exit /b 1
