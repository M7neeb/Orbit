@echo off
setlocal
cd /d "%~dp0"
echo ================= ORBIT CHECK =================
echo.
echo === Python ===
"Anwendung\.venv\Scripts\python.exe" --version
echo.
echo === Ollama CLI ===
where ollama 2>nul
ollama --version 2>nul
echo.
echo === Installed models ===
ollama list 2>nul
echo.
echo === Loaded models ===
ollama ps 2>nul
echo.
echo === ORBIT API ===
curl -s http://127.0.0.1:8765/api/health
echo.
echo.
echo === Does the model answer? The first time can take 1 to 2 minutes ===
curl -s --max-time 700 http://127.0.0.1:8765/api/ollama/test
echo.
echo.
echo === Last lines of the log ===
powershell -NoProfile -Command "if(Test-Path 'Protokolle\orbit.log'){Get-Content 'Protokolle\orbit.log' -Tail 15}else{'No log yet.'}"
echo.
echo === Self-development ===
curl -s http://127.0.0.1:8765/api/dev/status
echo.
echo.
pause
endlocal
