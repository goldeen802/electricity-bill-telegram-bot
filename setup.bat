@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Telegram Bill Bot - Setup
echo  (no administrator rights needed - just double-click)
echo ============================================================
echo.

REM ---------------------------------------------------------------
REM Find Python. Try PATH first (py launcher, then python); if neither
REM is on PATH, search the standard install folders. Works even when
REM "Add python.exe to PATH" was NOT ticked during install.
REM ---------------------------------------------------------------
set "PYEXE="
set "PYWRUN="
where py >nul 2>&1 && ( set "PYEXE=py" & set "PYWRUN=pyw.exe bot.py" )
if not defined PYEXE ( where python >nul 2>&1 && ( set "PYEXE=python" & set "PYWRUN=pythonw.exe bot.py" ) )
if not defined PYEXE for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python*") do if exist "%%~fD\python.exe" set "PYEXE=%%~fD\python.exe"
if not defined PYEXE for /d %%D in ("%ProgramFiles%\Python*") do if exist "%%~fD\python.exe" set "PYEXE=%%~fD\python.exe"
if not defined PYEXE for /d %%D in ("C:\Python*") do if exist "%%~fD\python.exe" set "PYEXE=%%~fD\python.exe"

if not defined PYEXE (
    echo ERROR: Could not find Python on this computer.
    echo.
    echo Please install Python 3 from https://www.python.org/downloads/
    echo Ticking "Add python.exe to PATH" is recommended but NOT required —
    echo this setup also looks in the normal install folder. Then run setup.bat again.
    echo.
    pause
    exit /b 1
)
echo Using Python: %PYEXE%
"%PYEXE%" --version
echo.

echo [1/3] Installing Python packages...
"%PYEXE%" -m pip install --upgrade pip
"%PYEXE%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo ERROR: package install failed. See the error above.
    pause
    exit /b 1
)
echo.

echo [2/3] Setting the bot to start automatically when you log in...
REM When found in a folder (not on PATH), pythonw.exe sits next to python.exe.
set "PYWPATH=%PYEXE:python.exe=pythonw.exe%"
set "LAUNCHER=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\TelegramBillBot.vbs"
> "%LAUNCHER%" echo Set sh = CreateObject("WScript.Shell")
>>"%LAUNCHER%" echo sh.CurrentDirectory = "%CD%"
if defined PYWRUN (
    >>"%LAUNCHER%" echo sh.Run "%PYWRUN%", 0, False
) else (
    >>"%LAUNCHER%" echo sh.Run """%PYWPATH%"" bot.py", 0, False
)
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
wscript.exe "%LAUNCHER%"

echo.
echo Done! The bot is running hidden now and will start automatically every
echo time you log in to Windows. No window will ever pop up.
echo.
echo To stop it and turn off auto-start later, double-click uninstall.bat.
echo.
pause
