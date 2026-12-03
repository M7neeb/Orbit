@echo off
setlocal
cd /d "%~dp0Anwendung"
:RUN
"%~dp0Anwendung\.venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
if exist "%~dp0Zwischenspeicher\ORBIT_RESTART.flag" (
  del "%~dp0Zwischenspeicher\ORBIT_RESTART.flag" >nul 2>nul
  echo ORBIT hat eine gepruefte Code-Aktualisierung uebernommen. Backend-Neustart ...
  timeout /t 2 /nobreak >nul
  goto RUN
)
echo ORBIT-Backend wurde beendet. Bei einem Fehler siehe Diagnose_ORBIT.bat.
pause
endlocal
