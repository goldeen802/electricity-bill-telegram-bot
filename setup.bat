@echo off
REM One-time setup: install dependencies and register a hidden auto-start task.
REM Run this once. The bot then launches automatically at login, with no window.

echo Installing Python dependencies...
pip install -r requirements.txt
if errorlevel 1 goto :error

REM pythonw.exe runs WITHOUT a console window. Below-normal priority so it never
REM competes with meeting apps. Working dir is fixed to this folder.
set "BOTDIR=%~dp0"
set "PYW=pythonw.exe"

echo Registering scheduled task "TelegramBillBot" (runs at logon, hidden)...
schtasks /Create /TN "TelegramBillBot" /SC ONLOGON /RL LIMITED /F ^
  /TR "cmd /c cd /d \"%BOTDIR%\" && start \"\" /B /BELOWNORMAL %PYW% bot.py"
if errorlevel 1 goto :error

echo.
echo Done. Starting the bot now as well...
cd /d "%BOTDIR%"
start "" /B /BELOWNORMAL %PYW% bot.py
echo The bot is running hidden and will auto-start at every login.
goto :eof

:error
echo Setup failed. Fix the error above and re-run setup.bat.
exit /b 1
