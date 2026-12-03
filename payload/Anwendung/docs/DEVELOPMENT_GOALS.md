# ORBIT development goals

ORBIT reads this file at the start of every self-development cycle. The user interface stays German;
this file is English so everyone working on ORBIT can read it.

## Main goal
ORBIT grows step by step into a personal assistant that runs entirely on the user's own PC. It plans,
carries out, documents and tests long tasks, can be interrupted, and continues after a restart. It keeps
improving itself until the agreed abilities exist and have been checked.

## Requirements already decided

1. **Windows 11.** Installed into a folder the user chooses, on the drive set aside for ORBIT.
2. **Local models through Ollama** as the first runtime. The default model is chosen from the model names
   that are really installed. Never guess model names.
3. **One model at a time.** At most one loaded model and one model request at a time inside ORBIT. Every
   part of ORBIT uses the same central model gateway.
4. **Default model plus an optional stronger model** for hard jobs. ORBIT switches only after the previous
   model is confirmed unloaded. Models loaded by other programs are never touched.
5. **Long-term memory.** Chats, tasks, decisions, projects, development cycles, tests, errors and
   checkpoints are stored locally. SQLite first; full-text search before vector search.
6. **Projects.** Active and interrupted work lives in `Zwischenspeicher`, finished and checked projects in
   `Projekte_Fertig`, with status files and checkpoints.
7. **Shared agent architecture.** Main, coding, research, task and PC agents share one queue and the same
   model manager. No separate model instances.
8. **Dashboard.** `ORBIT_Originalvorlage.html` is the visual starting point. The dashboard must use real
   backend functions; mock-ups are never called finished.
9. **Self-development.** Inside its allowed files ORBIT plans small changes on its own, tests them in its
   workshop, keeps them as git commits, applies them with a backup and undoes them when they fail. The
   self-development controller and its safety rules stay protected.
10. **Test, don't claim.** Only checks that really ran are recorded. Passing a syntax check does not prove
    that a feature is complete.
11. **Safety.** No free access to Windows or administrator rights, no arbitrary shell commands, no editing
    other programs' files, never deleting or moving model files. Risky actions need a separate permission
    feature.
12. **Its own software.** The goal is a standalone ORBIT app. A runtime of its own is a later research
    goal; app, runtime and model weights stay separate parts.

## Order of work

- Phase A: reliable local base, chat, database, model status, dashboard connected to the backend.
- Phase B: memory, project checkpoints, tasks, structured agents.
- Phase C: safe tool interfaces, research and PC actions with narrow permissions.
- Phase D: coding agent with workshop, real tests, backups, rollback and a readable history.
- Phase E: voice input and output, robust desktop app.
- Phase F: own runtime that replaces Ollama step by step, only after migration tests.

## How every cycle runs

1. Read the existing code and the open goals.
2. Plan exactly one small step that can be checked.
3. Change only allowed ORBIT files, in the workshop (`Werkstatt`, a git copy of ORBIT).
4. Run the syntax and safety checks, ORBIT's own tests, and a start probe (a second ORBIT starts with the
   change; the dashboard must load and every extension must load).
5. Only if all of that passes: commit in the workshop, back up the old files, apply the change, upload the
   commit to the branch `orbit-selbst` when a GitHub target is set.
6. Record changes, test results, errors and the next step.
7. After three rejected changes in a row, pause.
8. If ORBIT fails to start after a kept change, the start guard restores the old files and the commit is
   reverted in the workshop.
9. Self-development runs on its own while the PC is idle and pauses the moment the user is back.
10. Never report the overall goal as reached because one test passed.

## Status words

- `accepted`: passed all checks in the workshop, committed and applied with a backup.
- `rejected`: dropped; the running app is unchanged.
- `rolled_back`: was kept, but ORBIT did not start with it; the old files are back.
- `paused_user_back`: paused because the user returned; continues at the next idle time.
- `paused_cycle_limit`: paused safely; continue with "Weiterentwickeln".
- `model_reported_done`: the model says it is done. That is not an independent acceptance.
- `verified_complete`: only set later by an independent acceptance test suite.
