# ORBIT

ORBIT is a personal assistant that runs entirely on your own Windows PC. It chats through a language
model on your machine (via [Ollama](https://ollama.com)), keeps your conversations in a local
database, and can improve its own code in small steps that are checked before they are kept.

The app's interface is currently in German. An English interface is planned.

## What works today

- Chat with a local model, with the conversation history stored on your PC
- Memory: ORBIT notes what stays important from your chats (dates, plans, people, preferences) and
  uses it later. "Merk dir, ..." saves something right away, "Vergiss, ..." removes it again. The
  memory screen lists everything it knows, with search, edit and delete
- Tasks, projects, notes and appointments, added by simply saying so in the chat ("Neue Aufgabe:
  Referat bis Freitag", "Erinner mich morgen um 15 Uhr an ...") or in their own screens. Finish,
  move and list them by chat too
- Reminders as Windows notifications, also while the window is closed, with "done" and "snooze"
  buttons. Missed reminders arrive as one summary
- ORBIT on your phone, at home and on the go, through [Tailscale](https://tailscale.com): add it to
  the Home Screen, pair it once with a six-digit code, and it opens with chat and tasks. Reminders
  and replies arrive as notifications. Only paired phones get in, and the PC opens no port to the
  internet
- An optional Telegram bot: chat with ORBIT and get reminders with "done" and "snooze" buttons.
  It answers only the one Telegram account you link
- PC control from the chat, the phone and Telegram: open apps and websites, find and open files,
  volume and music, screenshots. Shutdown, closing apps, installing with winget and changing files
  outside ORBIT's drive always ask first, and every action is listed in the settings
- Web search when a question needs current facts: ORBIT searches DuckDuckGo, reads the best pages and
  lists them as sources under the answer. A browser panel shows those pages as plain text, follows
  links and opens the real page in its own window. Weather for where you are, from Open-Meteo
- Mail from iCloud and Gmail with an app password: one inbox for the last 30 days, search, replies and
  new mails, and mails written from the chat ("Schreib eine Mail an Lisa: ..."). Nothing is sent
  before you tap "Senden". A short summary of new mail every morning, written by your local model
- Your iCloud calendars and Google calendars in Termine, each with its colour. New appointments from
  ORBIT go into iCloud with an alarm, so the iPhone reminds you. Deleting one there asks first
- Skills in the format Claude and Codex use: take over the ones already on your PC, install a zip
  from someone else or a GitHub link, or write your own. Before installing, ORBIT shows what a skill
  may do. A skill only reaches the websites it names, and its scripts run only after you confirm each
  run at the PC. Any skill can be shared as a zip that also works in Claude and Codex
- WebUntis: your school timetable in Termine and in the chat ("Was habe ich morgen?"), with
  cancelled lessons and room changes marked, and a notice when something changes for today or tomorrow
- Daily backup of chats, memory and planner to a folder on another drive, kept for 14 days
- One model at a time: ORBIT unloads its own model before switching to another one, and stops if a
  different program has a model loaded
- Settings that adapt to your hardware: the context size follows your graphics card's memory
- A banner that says what is wrong and how to fix it (Ollama not running, model missing, model only
  partly in graphics memory)
- Self-development: ORBIT proposes a change to its own dashboard or extensions and tries it in its
  workshop, a git copy of itself. The change has to pass ORBIT's tests and a start probe before it
  is committed and applied. If ORBIT then fails to start, the old files come back by themselves.
  It works while the PC is idle and stops the moment you are back
- A desktop app with its own window and a tray icon, started with Windows if you want
- Updates inside the app. Small bug-fix releases can install themselves while the PC is idle
- Light and dark theme, a simple and a full settings view, Alt + number shortcuts for every screen,
  and a start screen you arrange yourself by dragging panels

Mail, tools and voice are planned (their panels are marked as coming later).

## Install

Download `ORBIT_<version>_x64-setup.exe` from [Releases](https://github.com/M7neeb/Orbit/releases)
and run it. To update an existing install, choose its folder; chats and settings stay. After that,
updates come through the app.

You need Windows 11 and [Ollama](https://ollama.com) with at least one model installed.
ORBIT never downloads, moves or deletes your chat models. Python comes with the setup; Git is needed
for self-development.

## Privacy

ORBIT keeps your chats, memory and settings on your PC and sends none of it anywhere. There is no
telemetry and no account. It goes online only in these cases:

- **Update check:** the app asks GitHub for the latest release every 6 hours. Turn it off under
  Einstellungen → Updates → "Nach Updates suchen".
- **World map:** while the map panel is open, it loads map tiles from OpenStreetMap and routes from
  the public OSRM server. Close the panel and nothing is loaded.
- **Meaning search:** only when you click "Suche nach Bedeutung einrichten", Ollama downloads the
  embedding model from ollama.com once.
- **Self-development on GitHub:** only if you enter a GitHub address in the settings, ORBIT pushes
  its own code changes there. Without it, they stay on your PC.
- **Phone access:** goes through Tailscale, an encrypted network between your own devices.
  Tailscale's servers help your phone find the PC; the traffic itself stays encrypted end to end.
- **Phone notifications:** once you allow notifications on a paired phone, reminders and replies go
  to that phone through Apple's or Google's push service. Their content is encrypted on the PC, so
  the push service cannot read it.
- **Telegram:** off until you turn it on. Then your messages to the bot and ORBIT's answers and
  reminders pass through Telegram's servers. The bot key stays in the Windows Credential Manager.
- **Screenshots:** saved in ORBIT's folder on your PC. They leave it only when you ask for one from
  the phone (over Tailscale) or from Telegram (through Telegram's servers).
- **Web search:** on unless you turn it off under Einstellungen → Internet. A short search query
  that ORBIT writes from your question goes to DuckDuckGo, and the pages it reads are loaded from
  their own sites. Addresses in your home network are never opened.
- **Weather:** your device's location, rounded to about a kilometre, or the city you entered, goes
  to Open-Meteo.
- **Mail and calendars:** only once you add an account. Mail and appointments then travel only
  between your PC and Apple or Google. The morning summary is written by your local model, and a
  copy goes to Telegram only if you turn that on. App passwords and the private address of a Google
  calendar, which works like a password, stay in the Windows Credential Manager. ORBIT treats what a
  mail says as text to read: it remembers nothing from it and does nothing on the PC because of it.
- **Skills:** a skill reaches only the websites in its list, through ORBIT, and never addresses in
  your home network. Keys you type for a skill stay in the Windows Credential Manager; ORBIT puts them
  only into requests to the site named for them, never into the chat or the model's prompt.
- **WebUntis:** only once you set it up. ORBIT then talks only to your school's WebUntis server,
  about every 30 minutes. The key or password stays in the Windows Credential Manager.

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by
[SignPath Foundation](https://signpath.org).

- Committers and reviewers: [Muneeb Ahmad Khan](https://github.com/M7neeb)
- Approvers: [Muneeb Ahmad Khan](https://github.com/M7neeb)

Every signed release is built by the GitHub Actions workflow in this repository from the tagged
source, and each signing request is approved by hand. Only the setup program is signed. See
[Privacy](#privacy) for what the program sends over the network.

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
package and the Windows setup, and publishes them as release `v<version>`, matching the `VERSION`
file.

Folder and file names inside the install (`Anwendung`, `Chats_und_Gedaechtnis`, ...) stay German so
existing installs keep working.

## License

MIT, see [LICENSE](LICENSE).
