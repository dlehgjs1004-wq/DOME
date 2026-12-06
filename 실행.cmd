@echo off
setlocal
cd /d "%~dp0"
if not exist "server.py" goto missing
if not exist "run_local.py" goto missing
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
if not errorlevel 1 goto usepy
python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
if not errorlevel 1 goto usepython
echo Python 3.10 or newer is required.
echo Install Python from https://www.python.org/downloads/windows/
echo Enable Add Python to PATH during installation.
goto end
:usepy
py -3 -u run_local.py
goto end
:usepython
python -u run_local.py
goto end
:missing
echo Missing files. Extract the entire ZIP before running this file.
:end
echo.
echo If an error appeared above, take a screenshot of this window.
pause
