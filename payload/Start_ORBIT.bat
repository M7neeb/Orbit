@echo off
setlocal
cd /d "%~dp0"
if not exist "Anwendung\.venv\Scripts\python.exe" (
  echo ORBIT is not installed yet. Run INSTALL-ORBIT.bat.
  pause
  exit /b 1
)
start "ORBIT Server" cmd /k call "%~dp0Start_ORBIT_Server.bat"
timeout /t 4 /nobreak >nul
start "" "http://127.0.0.1:8765"
endlocal
