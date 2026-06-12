@echo off
REM Turn off auto-start and stop the running bot. No admin needed.
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\TelegramBillBot.vbs" >nul 2>&1
REM Also remove any leftover scheduled task from older setups (ignore errors).
schtasks /Delete /TN "TelegramBillBot" /F >nul 2>&1
taskkill /IM pythonw.exe /F >nul 2>&1
echo Auto-start removed and the bot stopped.
echo.
pause
