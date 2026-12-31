"""Working on code in a chat: the project it is about, what has changed in it, and which commands may run there without asking."""
from __future__ import annotations

import asyncio
import difflib
import sqlite3
import subprocess
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import brains, desk
from . import main as orbit

router = APIRouter()
# So much of a change is shown. More of it is only counted.
MOST_LINES = 400
MOST_COMMANDS = 40
WORK = (
    "This chat is about the project “{name}” in {path}.{branch} Work in it like a careful programmer: read the code that matters before you change it, keep to the way it is written, "
    "and change only what the task needs. {may} Paths can be written from the top of the project, and commands run there unless you name another folder. "
    "After a change, run the project's own checks if it has any, read what they say, and go on until they pass. Say at the end what you changed and what you could not check."
)


def init(con: sqlite3.Connection) -> None:
    if "project" not in {row["name"] for row in con.execute("PRAGMA table_info(conversations)")}:
        con.execute("ALTER TABLE conversations ADD COLUMN project INTEGER")


def of(con: sqlite3.Connection, chat: str) -> Optional[dict]:
    """The folder a chat works in, or None. One that was taken out of its brain is no project any more."""
    row = con.execute("SELECT b.* FROM conversations c JOIN brains b ON b.id=c.project WHERE c.id=?", (chat,)).fetchone()
    return dict(row) if row else None


def choose(con: sqlite3.Connection, chat: str, number: Optional[int]) -> None:
    if number is not None and not con.execute("SELECT 1 FROM brains WHERE id=?", (number,)).fetchone():
        raise HTTPException(status_code=404, detail="This project is not connected any more.")
    con.execute("UPDATE conversations SET project=? WHERE id=?", (number, chat))
    if number is not None:
        # What one works on one also has to see.
        seen = brains.sees(con, chat)
        if number not in seen["brains"]:
            brains.keep(con, chat, {**seen, "brains": [*seen["brains"], number]})


def git(folder: str, *words: str) -> Optional[str]:
    """What git says, or None when the folder has none. It only ever reads."""
    try:
        # A repo can name programs in its own settings that git would start while it looks.
        done = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=", "--no-optional-locks", *words], cwd=folder, capture_output=True, timeout=10,
                              stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.decode("utf-8", "replace").strip("\n") if done.returncode == 0 else None


def about(folder: dict) -> str:
    """What the model is told about the project of the chat."""
    path = folder["path"]
    branch = git(path, "branch", "--show-current")
    state = git(path, "status", "--short", "--untracked-files=normal") if branch is not None else None
    may = "You may change its files with pc_file_edit and pc_file_write." if folder["edit"] else (
        "You can only read its files. When a change is needed, show it and say that the user can switch on “Let ORBIT change files” next to the project.")
    lines = [WORK.format(name=folder["name"], path=path, branch=f" It is on the branch {branch}." if branch else "", may=may)]
    if state:
        rows = state.splitlines()
        lines.append("Not committed yet:\n" + "\n".join(rows[:40]) + (f"\nand {len(rows) - 40} more" if len(rows) > 40 else ""))
    return "\n".join(lines)


# Commands ---------------------------------------------------------------------------------------------
def allowed(folder: dict) -> list[str]:
    return orbit.settings.get("project_commands", {}).get(folder["path"], [])


def allow(folder: dict, command: str) -> None:
    known = orbit.settings.get("project_commands", {})
    orbit.settings["project_commands"] = {**known, folder["path"]: [*(c for c in known.get(folder["path"], []) if c != command), command][-MOST_COMMANDS:]}
    orbit.save_settings()


# Changes ----------------------------------------------------------------------------------------------
def compare(before: Optional[bytes], now: Optional[bytes]) -> dict:
    """The difference between two states of a file, as lines that begin with a plus, a minus or a space."""
    def lines(raw: Optional[bytes]) -> Optional[list[str]]:
        try:
            return desk.decode(raw)[0].splitlines() if raw is not None else []
        except desk.DeskError:
            return None
    old, new = lines(before), lines(now)
    if old is None or new is None:
        return {"diff": "", "added": 0, "removed": 0}
    found = [line for line in difflib.unified_diff(old, new, lineterm="", n=3)][2:]
    out = {"added": sum(line.startswith("+") for line in found), "removed": sum(line.startswith("-") for line in found)}
    more = len(found) - MOST_LINES
    return {"diff": "\n".join(found[:MOST_LINES]) + (f"\n@@ {more} more lines @@" if more > 0 else ""), **out}


def changes(con: sqlite3.Connection, chat: str) -> list[dict]:
    """Every file ORBIT has written in a chat, from how it was at first to how it is now."""
    first: dict[str, dict] = {}
    for row in con.execute("SELECT id,path,before FROM pc_changes WHERE conversation_id=? AND kind='write' AND undone_at IS NULL ORDER BY id", (chat,)):
        first.setdefault(row["path"], {"start": row, "numbers": []})["numbers"].append(row["id"])
    folder, out = of(con, chat), []
    for path, found in first.items():
        start, place = found["start"], Path(path)
        try:
            before = (orbit.PC_BEFORE / str(start["id"])).read_bytes() if start["before"] else None
            now = place.read_bytes() if place.is_file() else None
        except OSError:
            continue
        if before == now:
            continue
        inside = folder is not None and desk.inside(place, Path(folder["path"]))
        out.append({"path": path, "name": place.relative_to(folder["path"]).as_posix() if inside else place.name, "new": before is None, "gone": now is None, "undo": found["numbers"][::-1], **compare(before, now)})
    return out


# routes -----------------------------------------------------------------------------------------------
class Choice(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=100)
    project: Optional[int] = None


@router.post("/api/chat/project")
async def project_choose(body: Choice):
    with orbit.db() as con:
        if not con.execute("SELECT 1 FROM conversations WHERE id=?", (body.conversation_id,)).fetchone():
            raise HTTPException(status_code=404, detail="This chat does not exist any more.")
        choose(con, body.conversation_id, body.project)
        return {"project": body.project, "sees": brains.sees(con, body.conversation_id)}


@router.get("/api/chat/changes")
async def changes_get(conversation_id: str):
    def look() -> dict:
        with orbit.db() as con:
            return {"changes": changes(con, conversation_id)}
    return await asyncio.to_thread(look)


@router.get("/api/projects/{number}/state")
async def project_state(number: int):
    """The branch and how much is not committed, for the line under the message box."""
    with orbit.db() as con:
        row = con.execute("SELECT * FROM brains WHERE id=?", (number,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="This project is not connected any more.")
    folder = dict(row)

    def look() -> dict:
        branch = git(folder["path"], "branch", "--show-current")
        state = git(folder["path"], "status", "--short") if branch is not None else None
        return {"branch": branch, "open": len(state.splitlines()) if state else 0, "edit": bool(folder["edit"]), "commands": allowed(folder)}
    return await asyncio.to_thread(look)


class Forget(BaseModel):
    command: str = Field(min_length=1, max_length=4000)


@router.post("/api/projects/{number}/forget")
async def command_forget(number: int, body: Forget, request: Request):
    """This command asks again."""
    orbit.pc_only(request)
    with orbit.db() as con:
        row = con.execute("SELECT path FROM brains WHERE id=?", (number,)).fetchone()
    if row:
        known = orbit.settings.get("project_commands", {})
        orbit.settings["project_commands"] = {**known, row["path"]: [c for c in known.get(row["path"], []) if c != body.command]}
        orbit.save_settings()
    return await project_state(number)
