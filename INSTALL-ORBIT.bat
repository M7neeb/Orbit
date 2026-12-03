@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install_ORBIT.ps1"
if errorlevel 1 (
  echo.
  echo Installation mit Fehler beendet. Details stehen oben.
  pause
)
endlocal
