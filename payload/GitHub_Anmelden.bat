@echo off
setlocal
cd /d "%~dp0"
echo Einmalige Anmeldung bei GitHub, damit ORBIT seine Aenderungen selbst hochladen kann.
if not exist "%~dp0Werkstatt\.git" (
  echo Die Werkstatt gibt es noch nicht. Bitte zuerst in ORBIT unter Einstellungen das GitHub-Ziel eintragen und speichern.
  pause
  exit /b 1
)
echo Gleich oeffnet sich ein GitHub-Fenster. Dort anmelden und ORBIT erlauben.
git -C "%~dp0Werkstatt" push -u origin orbit-selbst
if errorlevel 1 (
  echo Hochladen hat nicht geklappt. Die Meldung oben nennt den Grund, meist fehlt die Schreibberechtigung fuer das GitHub-Ziel.
) else (
  echo Fertig. ORBIT laedt seine gepruefte Arbeit ab jetzt selbst hoch.
)
pause
endlocal
