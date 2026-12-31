# ORBIT

ORBIT is a personal assistant that runs on your own Windows PC. It answers with a language model on
your machine (through [Ollama](https://ollama.com), llama.cpp or another local server), keeps your
chats in a local database, and gets things done while it answers. The app is in English; ORBIT answers
in the language you write in.

## What works today

- **The brain:** your chats, notes, facts, tasks and appointments as points of light in a brain you can
  turn, or on a planet, a star, a galaxy and more. Ask it something and the parts it used light up
- **Chat** with a local model that uses tools by itself: it searches the web, reads notes and mail, adds
  tasks and appointments, and works on the PC. Type `/` for commands: `/compact` sums up a long chat,
  `/brains` chooses what this chat may read, `/model` changes the model and its context
- **Code:** choose a project in a chat. ORBIT reads its code, changes files with undo and runs the checks you allow
- **Photos and files** go along with a message
- **Brains:** make several, and put folders of notes, projects and repos into each. Each chat uses only the ones you pick
- **Memory:** ORBIT notes what stays important from your chats and uses it later. The memory screen
  lists every fact, with search, edit and delete
- **Tasks, projects, notes and appointments,** in their own screens or by saying so in the chat
- **Reminders** as Windows notifications, also while the window is closed, with "Done" and "In 1 hour"
  buttons. Missed reminders arrive as one summary
- **On your phone,** at home and away, through [Tailscale](https://tailscale.com): add ORBIT to the Home
  Screen and pair it once with a six-digit code. Reminders and answers arrive as notifications. Only
  paired phones get in, and the PC opens no port to the internet
- **Telegram,** if you want it: the same chat as in the app, and reminders. The bot answers only the one
  account you link
- **Work on the PC** from the chat, the phone and Telegram: apps, windows, files, folders, commands, volume,
  music and screenshots. Anything risky asks first unless you give it full access, every action is listed, and file changes can be undone
- **Web:** ORBIT searches DuckDuckGo when a question needs current facts and names its sources. The Web
  screen shows pages as plain text and has the weather from Open-Meteo
- **Mail** from iCloud and Gmail with an app password: the last 30 days, search, replies and new mails.
  Nothing is sent before you tap "Send". A short summary of new mail comes every morning
- **Calendars** from iCloud and Google next to your own. New appointments can go into iCloud with an alarm,
  so the iPhone reminds you. Deleting one there asks first
- **Skills** in the format Claude and Codex use: take over the ones on your PC, install a zip or a GitHub
  link, or write your own. A skill only reaches the websites it names, and its scripts run only after
  you confirm each run at the PC
- **WebUntis:** your school timetable in the calendar and the chat, with a notice when a lesson changes for
  today or tomorrow
- **Daily backup** to a folder on another drive, kept for 14 days
- **Model settings** that fit your hardware: ORBIT measures how fast each setup writes and picks the best
  one. It loads one model at a time
- **Self-development:** ORBIT proposes a change to its own screens or extensions and tries it in a git copy of
  itself. The change has to pass ORBIT's tests and a trial start before it is kept. If ORBIT then fails
  to start, the old files come back by themselves. It works while the PC is idle
- **A desktop app** with its own window and a tray icon. Updates come inside the app, and small bug-fix
  releases can install themselves while the PC is idle

## Install

Download `ORBIT_<version>_x64-setup.exe` from [Releases](https://github.com/M7neeb/Orbit/releases)
and run it. After that, updates come through the app.

You need Windows 11 and a program that runs models: [Ollama](https://ollama.com) with at least one model,
or llama.cpp with a `.gguf` file. ORBIT never downloads, moves or deletes your chat models. Python comes
with the setup; Git is needed only for self-development.

If you have a version before 1.0, run the setup and choose the folder of your ORBIT. Chats and settings
stay, and ORBIT copies them before it changes anything.

What ORBIT keeps, in its own folder (some names are German, so that older installs keep working):

| Folder | What is in it |
|---|---|
| `Chats_und_Gedaechtnis\Datenbank` | chats, memory, tasks, notes, appointments and mails |
| `Anwendung\config` | the settings |
| `Backups_und_Versionen` | copies from before updates and from before each change ORBIT made to itself |
| `Protokolle` | the logs |

## Privacy

ORBIT keeps your chats, memory and settings on your PC and sends none of it anywhere. There is no
telemetry and no account. It goes online only in these cases:

- **Update check:** the app asks GitHub for the latest release every 6 hours. Turn it off under
  Settings → Updates.
- **Search by meaning:** only when you set it up under Settings → Memory. Ollama then downloads the
  extra model from ollama.com once.
- **A model on the internet:** only if you enter the address of one under Settings → Model. Your messages
  and what ORBIT reads for the answer then go to that service. Brains set to "Keep offline" do not.
- **Maps:** the place of an appointment opens in OpenStreetMap when you tap its map link.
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
- **Web search:** on unless you turn it off under Settings → Internet. A short search query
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
```

The tests start ORBIT against a small stand-in for Ollama (`tests/fake_ollama.py`) and drive the
dashboard in a real browser at desktop and phone width. The "Release" workflow (started
by hand or by a `v<version>` tag) builds the Windows setup and publishes it as release `v<version>`,
matching the `VERSION` file. What is new in a version stands in [CHANGES.md](CHANGES.md).

## License

MIT, see [LICENSE](LICENSE).
