@echo off
setlocal
cd /d "%~dp0"

call :find_python
if not defined PY (
    echo ERROR: Python not found. Run setup.bat first, or install Python 3.
    pause
    exit /b 1
)

%PY% run.py
if errorlevel 1 (
    echo.
    echo Something went wrong. See the error above.
    pause
)
exit /b

REM ------------------------------------------------------------
REM Locate a usable Python 3 interpreter, even when it is NOT on
REM PATH. Sets the PY variable to the command/path to use.
REM ------------------------------------------------------------
:find_python
set "PY="
py -3 --version >nul 2>nul && (set "PY=py -3" & goto :eof)
python --version >nul 2>nul && (set "PY=python" & goto :eof)
python3 --version >nul 2>nul && (set "PY=python3" & goto :eof)
for /d %%D in ("%LocalAppData%\Programs\Python\Python*") do if exist "%%D\python.exe" set "PY=%%D\python.exe"
if defined PY goto :eof
for /d %%D in ("%ProgramFiles%\Python*") do if exist "%%D\python.exe" set "PY=%%D\python.exe"
if defined PY goto :eof
for /d %%D in ("%ProgramFiles(x86)%\Python*") do if exist "%%D\python.exe" set "PY=%%D\python.exe"
goto :eof
