@echo off
setlocal
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass ^
  -File "%~dp0scripts\dev.ps1" %* < NUL
exit /b %ERRORLEVEL%
