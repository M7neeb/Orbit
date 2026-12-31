"""Photos and files that go along with a message. Pictures are shown to a model that can see; for any other, Windows reads the text in them."""
from __future__ import annotations

import asyncio
import secrets
import sqlite3
import subprocess
import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from . import desk
from . import main as orbit

router = APIRouter()
MOST_FILES, MOST_BYTES = 8, 25 * 1024 * 1024
# Longer texts would push the rest of the chat out of the model's view.
MOST_TEXT = 60_000
# So many of the newest pictures of a chat are shown again with each question. Older ones are only named.
MOST_PICTURES = 4
# What one picture takes of the context, in tokens.
PICTURE_TOKENS = 1300
UNSENT_S = 86_400
KINDS = {b"\x89PNG\r\n\x1a\n": ("image/png", ".png"), b"\xff\xd8\xff": ("image/jpeg", ".jpg"), b"GIF8": ("image/gif", ".gif")}
OCR = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function Wait-Result($op,$type){$t=$as.MakeGenericMethod($type).Invoke($null,@($op));$t.Wait()|Out-Null;$t.Result}
[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]|Out-Null
[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]|Out-Null
[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime]|Out-Null
$file=Wait-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:ORBIT_PICTURE)) ([Windows.Storage.StorageFile])
$stream=Wait-Result ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder=Wait-Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap=Wait-Result ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$result=Wait-Result ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
[Console]::OutputEncoding=[Text.Encoding]::UTF8
($result.Lines|%{$_.Text}) -join "`n"
"""


def folder() -> Path:
    return orbit.ROOT / "Chats_und_Gedaechtnis" / "Files"


def init(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS chat_files (id TEXT PRIMARY KEY, message_id INTEGER, name TEXT NOT NULL, kind TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL, "
                "file TEXT NOT NULL, text TEXT, created_at REAL NOT NULL)")
    con.execute("CREATE INDEX IF NOT EXISTS chat_files_message ON chat_files(message_id)")
    drop(con, "message_id IS NULL AND created_at<?", (time.time() - UNSENT_S,))


def drop(con: sqlite3.Connection, where: str, values: tuple) -> None:
    for row in con.execute(f"SELECT id,file FROM chat_files WHERE {where}", values).fetchall():
        con.execute("DELETE FROM chat_files WHERE id=?", (row["id"],))
        try:
            (folder() / row["file"]).unlink(missing_ok=True)
        except OSError as exc:
            orbit.log(f"A file of a chat could not be deleted: {exc}")


def shown(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "name": row["name"], "kind": row["kind"], "size": row["size"]}


def of(con: sqlite3.Connection, message_id: int) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM chat_files WHERE message_id=? ORDER BY created_at,rowid", (message_id,)).fetchall()


def check(con: sqlite3.Connection, ids: list[str], edited: Optional[int]) -> list[sqlite3.Row]:
    """The files that go with a new message. Only ones that were not sent yet, or that belonged to the message it replaces."""
    rows = []
    for one in dict.fromkeys(ids):
        row = con.execute("SELECT * FROM chat_files WHERE id=?", (one,)).fetchone()
        if row is None or row["message_id"] not in (None, edited):
            raise HTTPException(status_code=400, detail="One of the files is not there any more. Add it again.")
        rows.append(row)
    return rows


def picture(raw: bytes) -> Optional[tuple[str, str]]:
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return next((kind for start, kind in KINDS.items() if raw.startswith(start)), None)


def read_text(path: Path) -> str:
    """The words in a picture, found by Windows itself. Empty when there are none or it cannot."""
    if orbit.os.name != "nt":
        return ""
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", OCR], capture_output=True, timeout=30,
                              env={**orbit.os.environ, "ORBIT_PICTURE": str(path)}, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.decode("utf-8", "replace").strip()[:MOST_TEXT] if done.returncode == 0 else ""


async def give(rows: list[sqlite3.Row], sees: bool, left: int) -> tuple[str, list[dict], int]:
    """What the model gets of the files of one message: text for the question, and pictures. `left`: how many pictures may still be shown."""
    words, pictures = [], []
    for row in rows:
        name = row["name"].replace('"', "'")
        if row["kind"] == "text":
            words.append(f'<file name="{name}">\n{row["text"]}\n</file>')
        elif sees and left > 0:
            left -= 1
            pictures.append({"path": str(folder() / row["file"]), "mime": row["mime"]})
            words.append(f"[Picture: {name}]")
        elif sees:
            words.append(f"[An earlier picture, not shown again: {name}]")
        else:
            text = row["text"]
            if text is None:
                text = await asyncio.to_thread(read_text, folder() / row["file"])
                with orbit.db() as con:
                    con.execute("UPDATE chat_files SET text=? WHERE id=?", (text, row["id"]))
            words.append(f'<picture name="{name}">\nYou cannot see this picture, because the model has no part for pictures. Say so. '
                         + (f"This text was found in it:\n{text}" if text else "No text was found in it.") + "\n</picture>")
    return "\n\n".join(words), pictures, left


@router.post("/api/chat/files")
async def file_add(request: Request, name: str):
    """The file is the body itself, its name stands in the address."""
    name = " ".join(Path(name.replace("\\", "/")).name.split())[:120] or "File"
    if int(request.headers.get("content-length") or 0) > MOST_BYTES:
        raise HTTPException(status_code=413, detail="This file is larger than 25 MB.")
    raw = b""
    async for part in request.stream():
        raw += part
        if len(raw) > MOST_BYTES:
            raise HTTPException(status_code=413, detail="This file is larger than 25 MB.")
    if not raw:
        raise HTTPException(status_code=400, detail="This file is empty.")
    number, text = secrets.token_urlsafe(12), None
    if found := picture(raw):
        kind, (mime, ending) = "picture", found
    else:
        try:
            text = desk.decode(raw)[0].strip()
        except desk.DeskError:
            raise HTTPException(status_code=415, detail="ORBIT can read photos (JPG, PNG, WebP, GIF) and text files, such as notes, tables as CSV, and code.") from None
        kind, mime, ending = "text", "text/plain", ".txt"
        if len(text) > MOST_TEXT:
            text = f"{text[:MOST_TEXT]}\n(cut off here: the file has {len(text):,} characters)"
    folder().mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread((folder() / (number + ending)).write_bytes, raw)
    with orbit.db() as con:
        con.execute("INSERT INTO chat_files(id,name,kind,mime,size,file,text,created_at) VALUES(?,?,?,?,?,?,?,?)", (number, name, kind, mime, len(raw), number + ending, text, time.time()))
        return shown(con.execute("SELECT * FROM chat_files WHERE id=?", (number,)).fetchone())


@router.get("/api/chat/files/{number}")
async def file_get(number: str):
    with orbit.db() as con:
        row = con.execute("SELECT * FROM chat_files WHERE id=?", (number,)).fetchone()
    if row is None or not (folder() / row["file"]).is_file():
        raise HTTPException(status_code=404, detail="This file is not there any more.")
    return FileResponse(folder() / row["file"], media_type=row["mime"] if row["kind"] == "picture" else "text/plain; charset=utf-8",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=86400", "Content-Security-Policy": "default-src 'none'; img-src 'self'"})


@router.delete("/api/chat/files/{number}")
async def file_remove(number: str):
    """Only one that was not sent yet; the others go with their message."""
    with orbit.db() as con:
        drop(con, "id=? AND message_id IS NULL", (number,))
    return {"ok": True}
