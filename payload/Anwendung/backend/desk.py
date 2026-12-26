"""Work on the PC beyond single commands: text files in folders the user allowed, with a way back for every change,
and what was changed. Commands and other programs' windows are run by pc_driver and always ask first."""
from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Iterator, Mapping, Optional

from . import pc

MAX_TEXT = 1_000_000
PAGE = 12_000
KEEP_CHANGES = 300
# Never read or written, wherever they are: keys, other programs' data, and what git and PowerShell run by themselves.
CLOSED = {".obsidian", ".ssh", ".gnupg", ".aws", ".azure", ".kube", "appdata", ".git", "$recycle.bin", "windowspowershell", "powershell"}
# Open with full access to the PC.
OPEN_IN_FULL = {"appdata", ".obsidian"}
SKIP = {"node_modules", "__pycache__", ".venv", "venv", "dist", "build", "target"}


class DeskError(Exception):
    """What the model and the user are told."""


def init(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS pc_changes (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, conversation_id TEXT NOT NULL, kind TEXT NOT NULL, "
                "path TEXT NOT NULL, target TEXT, before INTEGER NOT NULL DEFAULT 0, after_hash TEXT, undone_at REAL)")
    if "change_id" not in {row[1] for row in con.execute("PRAGMA table_info(pc_log)")}:
        con.execute("ALTER TABLE pc_log ADD COLUMN change_id INTEGER")


# Where ------------------------------------------------------------------------------------------------
def inside(path: Path, folder: Path) -> bool:
    try:
        return os.path.commonpath([os.path.normcase(path), os.path.normcase(folder)]) == os.path.normcase(str(folder))
    except ValueError:
        return False


def on_network(raw: str) -> bool:
    """A path to another computer. Only asking whether it exists already signs in there with the user's name."""
    return raw.strip().strip('"').replace("/", "\\").startswith("\\\\")


class Desk:
    """The allowed folders and ORBIT's own ones, which stay closed even inside an allowed folder."""

    def __init__(self, folders: list[str], own: list[Path], env: Mapping[str, str], full: bool = False):
        self.folders = [Path(f) for f in folders] or ([Path.home()] if full else [])
        self.full = full
        self.closed = CLOSED - OPEN_IN_FULL if full else CLOSED
        self.own = [Path(os.path.realpath(p)) for p in own]
        self.env = env

    def problem(self, path: Path) -> Optional[str]:
        if pc.forbidden(path, self.env):
            return "This belongs to Windows or to installed programs."
        if any(inside(path, own) for own in self.own):
            return "These are ORBIT's own files."
        # Only below an allowed folder: which one that is, the user decides.
        home = max((len(f.parts) for f in map(Path, map(os.path.realpath, self.folders)) if inside(path, f)), default=0)
        if closed := next((p for p in path.parts[home:] if p.lower() in self.closed), None):
            return f"ORBIT does not touch anything in {closed}."
        return None

    def new_folder(self, raw: str) -> str:
        """Checks a folder the user wants to allow and returns how it is saved."""
        given = Path(raw.strip().strip('"'))
        if not given.is_absolute():
            raise DeskError("Please give the whole path, for example C:\\Users\\Name\\Documents.")
        if on_network(raw):
            raise DeskError("Only folders on this PC can be allowed.")
        if not given.is_dir():
            raise DeskError("This folder does not exist.")
        path = Path(os.path.realpath(given))
        if len(path.parts) <= 1:
            raise DeskError("A whole drive is too much. Choose a folder on it.")
        if inside(Path(os.path.realpath(Path.home())), path):
            raise DeskError("That is your whole user folder. Choose a folder in it, for example Documents.")
        if problem := Desk([str(path)], self.own, self.env).problem(path):
            raise DeskError(problem)
        return str(path)

    def allows(self, raw: str | Path) -> bool:
        if on_network(str(raw)):
            return False
        path = Path(os.path.realpath(raw))
        return Path(raw).is_absolute() and self.problem(path) is None and (self.full or any(inside(path, Path(os.path.realpath(f))) for f in self.folders))

    def path(self, raw: str) -> Path:
        """The real place of a path, or why ORBIT may not go there. A link that leads out of the folder counts as outside."""
        given = Path(raw.strip().strip('"'))
        if not self.folders:
            raise DeskError("The user has not allowed any folder yet. They can add one on the PC screen, under Folders.")
        if on_network(raw):
            raise DeskError("ORBIT only works with files on this PC.")
        if ":" in str(given)[len(given.drive):]:
            raise DeskError("This is not a file name.")
        # Windows drops dots and spaces at the end, so ".git." would become ".git".
        if any(p != p.rstrip(". ") for p in given.parts if p != ".."):
            raise DeskError("Names cannot end with a dot or a space.")
        if not given.is_absolute():
            first = given.parts[0].lower() if given.parts else ""
            # "Papers/list.txt" can also mean the list right in the allowed folder Papers.
            named = [f.joinpath(*given.parts[1:]) for f in self.folders if f.name.lower() == first and not (f / given.parts[0]).exists()]
            tries = [*(f / given for f in self.folders), *named]
            given = next((t for t in tries if t.exists()), (named or tries)[0])
        path = Path(os.path.realpath(given))
        if not self.full and not any(inside(path, Path(os.path.realpath(f))) for f in self.folders):
            raise DeskError(f"{path} is outside the folders the user has allowed: {', '.join(map(str, self.folders))}. They can add one on the PC screen, or allow it for a brain: open the brain on the Brain screen and switch on “ORBIT may change files”.")
        if problem := self.problem(path):
            raise DeskError(problem)
        return path

    def walk(self, start: Path, seconds: float = 5) -> Iterator[Path]:
        until = time.monotonic() + seconds
        for folder, folders, files in os.walk(start):
            folders[:] = sorted(f for f in folders if f.lower() not in self.closed | SKIP and not self.problem(Path(folder, f)))
            for name in sorted(files):
                if time.monotonic() > until:
                    return
                path = Path(folder, name)
                if not path.is_symlink() and not any(inside(path, own) for own in self.own):
                    yield path


# Text --------------------------------------------------------------------------------------------------
def decode(raw: bytes) -> tuple[str, str]:
    """The text and its encoding."""
    try:
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            return raw.decode("utf-16"), "utf-16"
        if raw.startswith(b"\xef\xbb\xbf"):
            return raw.decode("utf-8-sig"), "utf-8-sig"
    except UnicodeDecodeError:
        raise DeskError("The text in this file is damaged.") from None
    if b"\0" in raw[:8000]:
        raise DeskError("This is not a text file.")
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="surrogateescape"), "cp1252"


def load(path: Path) -> bytes:
    if not path.is_file():
        raise DeskError(f"There is no file {path}.")
    if path.stat().st_size > MAX_TEXT:
        raise DeskError("This file is too big. ORBIT reads text files up to 1 MB.")
    return path.read_bytes()


def read(path: Path, from_line: int = 1) -> str:
    if path.is_dir():
        entries = sorted(os.scandir(path), key=lambda e: (not e.is_dir(), e.name.lower()))
        lines = [f"{e.name}\\" if e.is_dir() else f"{e.name} ({e.stat().st_size:,} bytes)" for e in entries[:200]]
        return f"{path} holds:\n" + ("\n".join(lines) or "nothing") + (f"\nand {len(entries) - 200} more" if len(entries) > 200 else "")
    lines = decode(load(path))[0].splitlines()
    first = max(1, from_line)
    if first > max(1, len(lines)):
        raise DeskError(f"The file has only {len(lines)} lines.")
    out, size, at = [], 0, first - 1
    while at < len(lines) and (not out or size + len(lines[at]) < PAGE):
        out.append(lines[at] if len(lines[at]) <= PAGE else f"{lines[at][:PAGE]}\n(line {at + 1} goes on for {len(lines[at]) - PAGE:,} more characters)")
        size += len(lines[at]) + 1
        at += 1
    more = f"\n(lines {first} to {at} of {len(lines)}; go on with from_line {at + 1})" if at < len(lines) else ""
    return f"{path}:\n" + "\n".join(out) + more


def search(desk: Desk, words: str, start: Optional[Path]) -> str:
    want, hits = words.lower(), []
    for folder in [start] if start else desk.folders:
        for path in desk.walk(folder):
            if len(hits) >= 40:
                break
            if want in path.name.lower():
                hits.append(str(path))
            try:
                if path.stat().st_size > MAX_TEXT:
                    continue
                text = decode(path.read_bytes())[0]
            except (OSError, DeskError):
                continue
            hits += [f"{path}, line {n}: {line.strip()[:200]}" for n, line in enumerate(text.splitlines(), 1) if want in line.lower()][:5]
    return "\n".join(hits[:40]) or "Nothing found."


def edited(raw: bytes, old: str, new: str) -> bytes:
    text, encoding = decode(raw)
    if "\r\n" in text and old.replace("\r\n", "\n").replace("\n", "\r\n") in text:
        old, new = (t.replace("\r\n", "\n").replace("\n", "\r\n") for t in (old, new))
    count = text.count(old) if old else 0
    if count != 1:
        raise DeskError("The old text is not in the file exactly like this. Read it again." if not count else f"The old text is in the file {count} times. Give more of what is around it.")
    try:
        return text.replace(old, new).encode(encoding, errors="surrogateescape" if encoding == "cp1252" else "strict")
    except UnicodeEncodeError:
        return text.replace(old, new).encode("utf-8", errors="replace")


# Changes and the way back --------------------------------------------------------------------------------
def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def put(path: Path, raw: bytes) -> None:
    """All of the new text or none of it, even when the power goes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".orbit-part")
    try:
        part.write_bytes(raw)
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)


def write(con: sqlite3.Connection, store: Path, path: Path, raw: bytes, conversation_id: str) -> int:
    """Writes a file and keeps what was there before. Returns the number for undo."""
    if path.is_dir():
        raise DeskError(f"{path} is a folder.")
    before = path.read_bytes() if path.exists() else None
    if before == raw:
        raise DeskError("The file already looks exactly like this.")
    number = con.execute("INSERT INTO pc_changes(at,conversation_id,kind,path,before,after_hash) VALUES(?,?,'write',?,?,?)",
                         (time.time(), conversation_id, str(path), int(before is not None), digest(raw))).lastrowid
    if before is not None:
        store.mkdir(parents=True, exist_ok=True)
        (store / str(number)).write_bytes(before)
    put(path, raw)
    tidy(con, store)
    return number


def moved(con: sqlite3.Connection, path: str, target: str, conversation_id: str) -> int:
    return con.execute("INSERT INTO pc_changes(at,conversation_id,kind,path,target) VALUES(?,?,'move',?,?)", (time.time(), conversation_id, path, target)).lastrowid


def tidy(con: sqlite3.Connection, store: Path) -> None:
    for row in con.execute("SELECT id FROM pc_changes WHERE id<=(SELECT MAX(id) FROM pc_changes)-?", (KEEP_CHANGES,)).fetchall():
        try:
            (store / str(row[0])).unlink(missing_ok=True)
        except OSError:
            # Tried again next time. A change that was just made must not lose its way back over this.
            continue
        con.execute("DELETE FROM pc_changes WHERE id=?", (row[0],))


def undo(con: sqlite3.Connection, store: Path, desk: Desk, number: Optional[int], conversation_id: Optional[str] = None) -> str:
    """Takes one change back, or the newest of a chat. What was changed by hand since then is left alone."""
    row = con.execute("SELECT * FROM pc_changes WHERE undone_at IS NULL AND " + ("id=?" if number else "conversation_id=? ORDER BY id DESC LIMIT 1"), (number or conversation_id,)).fetchone()
    if row is None:
        raise DeskError("There is nothing to undo here." if not number else "This was already undone, or it is too long ago.")
    path = Path(row["path"])
    if row["kind"] == "move":
        target = Path(row["target"])
        if not os.path.lexists(target):
            raise DeskError(f"{target} is not there any more.")
        if os.path.lexists(path):
            raise DeskError(f"There is something new at {path}.")
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(target, path)
        text = f"{path.name} is back in {path.parent}."
    else:
        if desk.problem(Path(os.path.realpath(path))):
            raise DeskError("ORBIT may not write there any more.")
        now = path.read_bytes() if path.is_file() else None
        if now is None or digest(now) != row["after_hash"]:
            raise DeskError(f"{path.name} was changed after that, so it stays as it is.")
        if row["before"]:
            put(path, (store / str(row["id"])).read_bytes())
            text = f"{path.name} is as it was before."
        else:
            # A new file goes out of the way and is not lost.
            store.mkdir(parents=True, exist_ok=True)
            shutil.move(path, store / str(row["id"]))
            text = f"{path.name} is gone again."
    con.execute("UPDATE pc_changes SET undone_at=? WHERE id=?", (time.time(), row["id"]))
    return text
