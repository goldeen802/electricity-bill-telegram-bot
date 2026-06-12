@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Telegram Bill Bot - Setup
echo  (no administrator rights needed - just double-click)
echo ============================================================
echo.

REM --- Find Python (prefer the "py" launcher, fall back to python) ---
set "PY="
where py >nul 2>&1 && set "PY=py"
if not defined PY ( where python >nul 2>&1 && set "PY=python" )
if not defined PY (
    echo ERROR: Could not find Python on this computer.
    echo Install Python 3 from https://www.python.org/downloads/
    echo During install, tick "Add python.exe to PATH", then run setup.bat again.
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

echo [2/3] Setting the bot to start automatically when you log in...
REM Write a tiny launcher into THIS user's Startup folder. No admin needed.
REM It runs the bot windowless via pyw (falls back to pythonw) from this folder.
set "LAUNCHER=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\TelegramBillBot.vbs"
> "%LAUNCHER%" echo Set sh = CreateObject("WScript.Shell")
>>"%LAUNCHER%" echo sh.CurrentDirectory = "%CD%"
>>"%LAUNCHER%" echo On Error Resume Next
>>"%LAUNCHER%" echo sh.Run "pyw.exe bot.py", 0, False
>>"%LAUNCHER%" echo If Err.Number ^<^> 0 Then sh.Run "pythonw.exe bot.py", 0, False
if not exist "%LAUNCHER%" (
    echo.
    echo ERROR: could not create the auto-start launcher.
    pause
    exit /b 1
)
echo.

echo [3/3] Starting the bot now (hidden)...
REM Stop any previous hidden instance first so we never run two at once.
taskkill /IM pythonw.exe /F >nul 2>&1
wscript.exe "%~dp0start_bot.vbs"

echo.
echo Done! The bot is running hidden now and will start automatically every
echo time you log in to Windows. No window will ever pop up.
echo.
echo To stop it and turn off auto-start later, double-click uninstall.bat.
echo.
pause
