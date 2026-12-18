@echo off
rem CLAUDE_BW_TABS.BAT - starts CLAUDE_BW_TABS.PY from the folder this file is in.
rem Keep this file in the same folder as CLAUDE_BW_TABS.PY. Double-click it to start.
setlocal
cd /d "%~dp0"
set "SCRIPT=CLAUDE_BW_TABS.PY"

if not exist "%~dp0%SCRIPT%" goto :noscript

rem Find Python: first the py launcher, then python on PATH.
set "PY="
set "PYW="
py -3 -c "import sys" >nul 2>&1
if not errorlevel 1 (
  set "PY=py -3"
  set "PYW=pyw -3"
  goto :found
)
python -c "import sys" >nul 2>&1
if not errorlevel 1 (
  set "PY=python"
  set "PYW=pythonw"
  goto :found
)
echo.
echo Python was not found.
echo Install it from https://www.python.org/downloads/
echo On the installer's first screen, tick "Add python.exe to PATH".
echo See "First-time setup" in README.md.
echo.
pause
exit /b 1

:found
rem Check the parts the script needs before starting it.
%PY% -c "import PyQt6.QtWebEngineWidgets" >nul 2>&1
if errorlevel 1 (
  echo.
  echo Python is installed, but PyQt6 or PyQt6-WebEngine is missing.
  echo Open PowerShell and run:
  echo   pip install PyQt6 PyQt6-WebEngine
  echo Then double-click this file again.
  echo.
  pause
  exit /b 1
)

rem Start without a console window. If that fails, run with one and show any error.
start "" %PYW% "%~dp0%SCRIPT%"
if errorlevel 1 (
  %PY% "%~dp0%SCRIPT%"
  if errorlevel 1 pause
)
endlocal
exit /b 0

:noscript
echo.
echo Cannot find %SCRIPT% in this folder:
echo   %~dp0
echo Keep this .bat file in the same folder as %SCRIPT%.
echo.
pause
exit /b 1
