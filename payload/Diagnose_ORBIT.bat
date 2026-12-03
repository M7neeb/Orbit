@echo off
setlocal
cd /d "%~dp0"
echo ================= ORBIT DIAGNOSE =================
echo.
echo === Python ===
"Anwendung\.venv\Scripts\python.exe" --version
echo.
echo === Ollama CLI ===
where ollama 2>nul
ollama --version 2>nul
echo.
echo === Installierte Modelle ===
ollama list 2>nul
echo.
echo === Geladene Modelle ===
ollama ps 2>nul
echo.
echo === ORBIT API ===
curl -s http://127.0.0.1:8765/api/health
echo.
echo.
echo === Ollama-Selbsttest (Modell antwortet?) - kann beim ersten Laden 1-2 Minuten dauern ===
curl -s --max-time 700 http://127.0.0.1:8765/api/ollama/test
echo.
echo.
echo === Letzte Zeilen Protokoll ===
powershell -NoProfile -Command "if(Test-Path 'Protokolle\orbit.log'){Get-Content 'Protokolle\orbit.log' -Tail 15}else{'Noch kein Protokoll.'}"
echo.
echo === Selbstentwicklung ===
curl -s http://127.0.0.1:8765/api/dev/status
echo.
echo.
pause
endlocal
