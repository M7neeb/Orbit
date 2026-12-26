@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install_ORBIT.ps1"
if errorlevel 1 (
  echo.
  echo The setup stopped with an error. The lines above say why.
  pause
)
endlocal
