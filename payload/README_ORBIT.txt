ORBIT 0.14.0
============

ORBIT is an assistant that runs on your own PC, with a model on your PC. This file says where things are.
The full list of what it can do is at https://github.com/M7neeb/Orbit.

NEW IN 0.14.0
- New screens for everything: the brain, chat, calendar, tasks, notes, mail, web, memory, the PC and the settings. Ctrl + K finds anything.
- The app is in English. ORBIT answers in the language you write in.
- ORBIT does things by itself while it answers: it looks up the web, reads your notes, adds tasks and appointments, drafts mails and works on the PC. Anything risky asks you first.
- Work on the PC goes further: files and folders, commands and other programs, with undo.
- Brains: connect folders of notes or code, and choose for each chat which ones ORBIT may read.
- Commands in the chat: type / to see them. /compact sums up a long chat, /brains and /model change what this chat uses.
- Besides Ollama, ORBIT can run models with its own llama.cpp server and find the fastest setup for your PC.
- Skills in the format that Claude and Codex use, and your school timetable from WebUntis.
- Telegram answers with the same chat as the app.

START AND STOP
Start_ORBIT.bat                   starts ORBIT and opens it in the browser
Stop_ORBIT.bat                    stops it
Diagnose_ORBIT.bat                shows what is wrong if ORBIT does not answer
Rollback_ORBIT_LastChange.bat     undoes the last change ORBIT made to itself
GitHub_Anmelden.bat               signs in to GitHub, only if ORBIT should upload its own changes
ORBIT runs at http://127.0.0.1:8765, Ollama at http://127.0.0.1:11434.

FOLDERS
Some names are German, so that older installs keep working.
Anwendung                         the program
Anwendung\config\settings.json    the settings
Chats_und_Gedaechtnis\Datenbank   chats, memory, tasks, notes and appointments
Backups_und_Versionen             daily copies, and the files from before each change
Zwischenspeicher                  unfinished work
Protokolle                        the logs

SELF-DEVELOPMENT
ORBIT can improve its own screens and extensions. You start it under Settings, Self-development, or let it
work while you are away. Every change is tried in a copy first and thrown away if a test fails. ORBIT's core,
its settings, the setup and your models are locked. These checks are no full protection against bad code,
so keep the daily backup on.
