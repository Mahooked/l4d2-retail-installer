@echo off
rem Unofficial Left 4 Dead 2 (2009) retail disc installer - launcher
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\install.ps1" %*
if errorlevel 1 (
  echo.
  echo Installer finished with errors. See messages above.
  pause
)