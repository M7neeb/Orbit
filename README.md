# ORBIT

ORBIT is a personal assistant that runs entirely on your own Windows PC. It chats through a language
model on your machine (via [Ollama](https://ollama.com)), keeps your conversations in a local
database, and can improve its own code in small steps that are checked before they are kept.

The app's interface is currently in German. An English interface is planned.

## What works today

- Chat with a local model, with the conversation history stored on your PC
- One model at a time: ORBIT unloads its own model before switching to another one, and stops if a
  different program has a model loaded
- An optional bigger model for hard jobs (self-development uses it)
- Settings that adapt to your hardware: the context size follows your graphics card's memory
- A warning banner that says what is wrong and how to fix it (Ollama not running, model missing,
  model only partly in graphics memory)
- Self-development: ORBIT proposes a change to its own dashboard or extensions and tries it in its
  workshop, a git copy of itself. The change has to pass ORBIT's tests and a start probe (a second
  ORBIT starts with it) before it is committed and applied. If ORBIT then fails to start, the start
  guard puts the old files back and the commit is reverted
- Works while the PC is idle: it starts after a set time without keyboard or mouse input, never while
  a game or video runs fullscreen, and pauses the moment you are back or write in the chat
- Optional: its commits go to a branch (`orbit-selbst`) on GitHub; the dashboard lists the last 24 hours

Calendar, mail, map and voice are planned (see the dashboard tiles marked as not ready).

## Install

1. Download the latest `ORBIT_<version>.zip` from
   [Releases](https://github.com/M7neeb/Orbit/releases) and unzip all of it.
2. Double-click `INSTALL-ORBIT.bat` (for an existing install: `UPDATE-ORBIT.bat`).
3. Run `Start_ORBIT.bat` and open http://127.0.0.1:8765.

You need Windows 11 and Ollama with at least one model installed. The installer gets Python 3.12
and Git through WinGet if they are missing. ORBIT never downloads, moves or deletes model files.

## Development

```
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest tests payload/Anwendung/tests
python tools/build_release.py
```

The tests start ORBIT against a small stand-in for Ollama (`tests/fake_ollama.py`) and drive the
dashboard in a real browser at desktop and phone width. `tools/build_release.py` builds the install
package into `dist/`. The "Release" workflow (started by hand or by a `v<version>` tag) builds the
package and publishes it as release `v<version>`, matching the `VERSION` file.

Folder and file names inside the install (`Anwendung`, `Chats_und_Gedaechtnis`, ...) stay German so
existing installs keep working.

## License

MIT, see [LICENSE](LICENSE).
