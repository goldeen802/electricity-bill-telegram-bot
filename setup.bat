@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Telegram Bill Bot - First-Time Setup
echo ============================================================
echo.

REM --- Find Python (prefer the "py" launcher, fall back to python) ---
set "PY="
where py >nul 2>&1 && set "PY=py"
if not defined PY ( where python >nul 2>&1 && set "PY=python" )
if not defined PY (
    echo ERROR: Could not find Python on this computer.
    echo Install Python 3 from https://www.python.org/downloads/
    echo During install, tick "Add python.exe to PATH", then re-run setup.bat.
    echo.
    pause
    exit /b 1
)
echo Using Python: %PY%
%PY% --version
echo.

echo [1/3] Installing Python packages...
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo ERROR: package install failed. See the error above.
    pause
    exit /b 1
)
echo.

echo [2/3] Registering hidden auto-start (runs at every login, no window)...
schtasks /Create /TN "TelegramBillBot" /SC ONLOGON /RL LIMITED /F /TR "wscript.exe \"%~dp0start_bot.vbs\""
if errorlevel 1 (
    echo.
    echo ERROR: could not register the scheduled task. See the error above.
    pause
    exit /b 1
)
echo.

echo [3/3] Starting the bot now (hidden)...
REM Stop any previous hidden instance first so we never run two at once.
taskkill /IM pythonw.exe /F >nul 2>&1
wscript.exe "%~dp0start_bot.vbs"

echo.
echo Done. The bot is running hidden and will auto-start at every login.
echo To remove it later, run uninstall.bat.
echo.
pause
