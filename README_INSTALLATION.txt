HINWEIS 0.13.0: ORBIT gibt es jetzt als Windows-Programm. Am einfachsten: ORBIT_0.13.0_x64-setup.exe von der GitHub-Seite (Releases) starten und deinen bisherigen ORBIT-Ordner als Ziel wählen. Chats und Einstellungen bleiben. Ab dann kommen Updates in der App. Details: ERSTE_SCHRITTE_0.13.0.txt.
Ohne Setup geht es weiter wie bisher: UPDATE-ORBIT.bat für ein bestehendes ORBIT, INSTALL-ORBIT.bat für ein neues.

ORBIT – EIN-KLICK-INSTALLATION
==============================

1. ZIP-Datei vollständig entpacken (nicht direkt aus der ZIP starten).
2. Den Ordner „ORBIT_Selbstentwicklungs_Installer_0.13.0“ öffnen.
3. „INSTALL-ORBIT.bat“ doppelklicken.
4. Installationsort bestätigen oder einen leeren Zielordner auf der ORBIT-SSD wählen.
5. Falls Ollama bereits lokale Modelle hat, das gewünschte Modell auswählen. Gemma/Heretic wird bevorzugt erkannt.
6. Nach der Installation ORBIT starten.
7. Im Dashboard unter „Einstellungen“ bei Bedarf das lokale Modell wählen.
8. Im ORBIT-Chat einmal schreiben: „Entwickle dich selbst“.

Der Installer versucht, Python 3.12 und Ollama bei Bedarf über WinGet zu installieren. Dafür werden Internetzugriff und WinGet benötigt. Er lädt keine Modellgewichte herunter und löscht oder verschiebt keine vorhandenen Modelle.

ORBIT läuft lokal unter http://127.0.0.1:8765.
Die lokale Ollama-API läuft unter http://127.0.0.1:11434.

WICHTIG
- Das Paket enthält den Startkern und die vorbereitete autonome Entwicklungsschleife, nicht bereits die komplette langfristige ORBIT-Vision.
- Modelländerungen sind noch nicht aktiviert: ein konfiguriertes Standardmodell wird verwendet. ORBIT bricht ab, wenn mehrere oder ein falsches Modell geladen sind.
- Der Selbstentwickler darf nicht den zentralen Modellmanager, den geschützten Controller, Installer, Einstellungen oder fremde Dateien verändern.
- Die eingebauten Prüfungen sind statische Prüfungen und kein vollständiger Windows-Sandbox-Schutz oder Ersatz für fachliche Integrationstests.
- Kalender, E-Mail, Sprachsteuerung, weitreichende PC-Steuerung und eine eigene Inferenz-Laufzeit sind noch nicht fertig implementiert.

Weitere Details stehen nach der Installation in README_ORBIT.txt.
