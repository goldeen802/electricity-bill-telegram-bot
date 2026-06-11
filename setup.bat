@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Electricity Bill Pipeline - First-Time Setup
echo ============================================================
echo.

call :find_python
if not defined PY (
    echo ERROR: Could not find a Python 3 installation on this computer.
    echo.
    echo Install Python 3 from https://www.python.org/downloads/
    echo   - During install, tick "Add python.exe to PATH" if you can.
    echo   - Even without that tick, this script finds Python via the
    echo     "py" launcher or the standard install folders.
    echo.
    pause
    exit /b 1
)

echo Using Python: %PY%
%PY% --version
echo.

echo [1/2] Installing Python packages...
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo ERROR: package install failed. See the error above.
    pause
    exit /b 1
)

echo.
echo [2/2] Installing Playwright browser (Chromium)...
%PY% -m playwright install chromium
if errorlevel 1 (
    echo.
    echo ERROR: Playwright browser install failed.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  Setup complete!
echo.
echo  Next steps:
echo    1. Fill in real phone numbers in config.json (room_contacts)
echo    2. Place House Fund.xlsm in this folder
echo    3. Place your Maybank QR image at assets/maybank_qr.jpeg
echo    4. Run:  run.bat
echo ============================================================
pause
exit /b 0

REM ------------------------------------------------------------
REM Locate a usable Python 3 interpreter, even when it is NOT on
REM PATH. Sets the PY variable to the command/path to use.
REM ------------------------------------------------------------
:find_python
set "PY="
REM 1) The "py" launcher is installed to a PATH location by the
REM    official installer even when python.exe is not added to PATH.
py -3 --version >nul 2>nul && (set "PY=py -3" & goto :eof)
REM 2) python / python3 already on PATH
python --version >nul 2>nul && (set "PY=python" & goto :eof)
python3 --version >nul 2>nul && (set "PY=python3" & goto :eof)
REM 3) Standard per-user install folder
for /d %%D in ("%LocalAppData%\Programs\Python\Python*") do if exist "%%D\python.exe" set "PY=%%D\python.exe"
if defined PY goto :eof
REM 4) Standard all-users install folders
for /d %%D in ("%ProgramFiles%\Python*") do if exist "%%D\python.exe" set "PY=%%D\python.exe"
if defined PY goto :eof
for /d %%D in ("%ProgramFiles(x86)%\Python*") do if exist "%%D\python.exe" set "PY=%%D\python.exe"
goto :eof
