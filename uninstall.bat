@echo off
REM Remove the auto-start task and stop the running bot.
schtasks /Delete /TN "TelegramBillBot" /F
taskkill /IM pythonw.exe /F >nul 2>&1
echo Removed auto-start task and stopped the bot.
echo.
pause
