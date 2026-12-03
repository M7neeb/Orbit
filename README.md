# ORBIT

ORBIT ist ein lokaler persönlicher Assistent für Windows 11. Er chattet über ein Sprachmodell, das auf
dem eigenen PC läuft (Ollama), speichert Gespräche lokal und entwickelt seinen eigenen Code in kleinen,
geprüften Schritten weiter.

## Installation

1. Unter [Releases](https://github.com/M7neeb/Orbit/releases) die neueste `ORBIT_<Version>.zip` laden
   und vollständig entpacken.
2. `INSTALL-ORBIT.bat` doppelklicken (bestehende Installation: `UPDATE-ORBIT.bat`).
3. Danach `Start_ORBIT.bat` starten und http://127.0.0.1:8765 öffnen.

Voraussetzungen: Windows 11, [Ollama](https://ollama.com) mit mindestens einem installierten Modell.
Python 3.12 installiert der Installer bei Bedarf über WinGet.

## Entwicklung

```
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest tests payload/Anwendung/tests
python tools/build_release.py
```

Die Tests starten ORBIT mit einem Ersatz für Ollama und bedienen das Dashboard im Browser
(Desktop- und Handybreite). `tools/build_release.py` baut das Installationspaket nach `dist/`.
Der Workflow „Release“ (von Hand gestartet oder durch einen Tag `v<Version>`) baut das Paket und veröffentlicht es als Release `v<Version>` passend zur Datei `VERSION`.

## Lizenz

MIT, siehe [LICENSE](LICENSE).
