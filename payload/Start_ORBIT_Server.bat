@echo off
setlocal
cd /d "%~dp0Anwendung"
:RUN
"%~dp0Anwendung\.venv\Scripts\python.exe" -m backend.guard
"%~dp0Anwendung\.venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
if exist "%~dp0Zwischenspeicher\ORBIT_RESTART.flag" (
  del "%~dp0Zwischenspeicher\ORBIT_RESTART.flag" >nul 2>nul
  echo ORBIT took over a tested change to itself. Restarting ...
  timeout /t 2 /nobreak >nul
  goto RUN
)
if exist "%~dp0Zwischenspeicher\ORBIT_PENDING_CHECK.json" (
  echo ORBIT did not start after a change to itself. Trying once more, then the change is taken back ...
  timeout /t 3 /nobreak >nul
  goto RUN
)
echo ORBIT has stopped. If that was an error, run Diagnose_ORBIT.bat.
pause
endlocal
