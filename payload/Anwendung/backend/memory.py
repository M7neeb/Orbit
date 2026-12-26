"""ORBIT's long-term memory: facts about the user, found again by meaning, and daily backups.

Vectors come from a small embedding model in Ollama (bge-m3 by default). Without it everything still
works with word matching; meaning search is better, not required.
"""
from __future__ import annotations

import array
import datetime
import json
import math
import re
import shutil
import sqlite3
import time
from pathlib import Path

try:
    import numpy as np
except ImportError:  # older installs updated without the new requirements
    np = None

EMBED_MODEL = "bge-m3"
BACKUP_PREFIX = "ORBIT_Sicherung_"
KEEP_BACKUPS = 14
KEEP_UPDATE_COPIES = 3
SAME_FACT = 0.9  # a new fact this close to an old one replaces it
FORGET_MATCH = 0.6
FACT_MATCH = 0.3
MESSAGE_MATCH = 0.55
ALL_FACTS_UP_TO = 40  # with few facts ORBIT simply reads all of them
LEARN_MARKER = "ORBIT long-term memory"

LEARN_PROMPT = f"""{LEARN_MARKER}. Read the last exchange between the user and ORBIT.
Write down only what stays important beyond this chat: facts about the user, their plans, appointments,
likes, people, projects, devices. No questions, no general information, and nothing that only ORBIT said
and the user did not confirm. Each entry is one short sentence about the user in the third person
("The user ..."), in English, with the date if one was mentioned.
Answer only with JSON: {{"facts": ["..."]}}. If there is nothing, {{"facts": []}}."""

_WORD = re.compile(r"\w{3,}", re.U)
_STOP = {"der", "die", "das", "und", "ist", "ich", "mir", "mich", "mein", "meine", "dass", "habe", "hat", "ein", "eine",
         "einen", "nutzer", "nicht", "mit", "für", "von", "auf", "bin", "sind", "wie", "was", "the", "and",
         "user", "are", "was", "has", "have", "had", "not", "that", "this", "with", "for", "from", "what", "when", "how", "about", "his", "her", "their", "you"}


def init(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS memories (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, "
                "source TEXT NOT NULL, conversation_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, "
                "vector BLOB, vector_model TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS message_vectors (message_id INTEGER PRIMARY KEY, vector BLOB NOT NULL, "
                "vector_model TEXT NOT NULL)")
    if "forgotten" not in {row[1] for row in con.execute("PRAGMA table_info(messages)")}:
        # Forgotten messages stay in the chat history but are never brought back as memory.
        con.execute("ALTER TABLE messages ADD COLUMN forgotten INTEGER NOT NULL DEFAULT 0")


# learned facts ------------------------------------------------------------------------------------
def parse_facts(answer: str) -> list[str]:
    try:
        data = json.loads(answer)
    except (json.JSONDecodeError, TypeError):
        return []
    facts = data.get("facts") if isinstance(data, dict) else None
    if not isinstance(facts, list):
        return []
    found = []
    for fact in facts:
        if isinstance(fact, str) and 3 <= len(fact.strip()) <= 300 and fact.strip() not in found:
            found.append(fact.strip())
    return found[:5]


# vectors ------------------------------------------------------------------------------------------
def pack(vector: list[float]) -> bytes:
    return array.array("f", vector).tobytes()


def unpack(blob: bytes) -> array.array:
    values = array.array("f")
    values.frombytes(blob)
    return values


def similarities(query: list[float], blobs: list[bytes]) -> list[float]:
    """Cosine similarity of the query with each stored vector."""
    if not blobs:
        return []
    if np is not None:
        q = np.asarray(query, dtype=np.float32)
        matrix = np.vstack([np.frombuffer(b, dtype=np.float32) for b in blobs])
        norms = np.linalg.norm(matrix, axis=1) * (np.linalg.norm(q) or 1.0)
        norms[norms == 0] = 1.0
        return [float(s) for s in matrix @ q / norms]
    q_norm = math.sqrt(sum(x * x for x in query)) or 1.0
    result = []
    for blob in blobs:
        vector = unpack(blob)
        norm = math.sqrt(sum(x * x for x in vector)) or 1.0
        result.append(sum(a * b for a, b in zip(query, vector)) / (q_norm * norm))
    return result


def words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP}


def word_score(query: str, text: str) -> float:
    """Share of the query's words that appear in the text (0 to 1)."""
    wanted = words(query)
    if not wanted:
        return 0.0
    have = words(text)
    # "Klausur" should still find "Klausuren": compare word stems loosely.
    hits = sum(1 for w in wanted if any(h.startswith(w[:5]) or w.startswith(h[:5]) for h in have))
    return hits / len(wanted)


def score(query: str, text: str, query_vector: list[float] | None, blob: bytes | None) -> float:
    if query_vector is not None and blob:
        return similarities(query_vector, [blob])[0]
    return word_score(query, text)


def _copy_database(db_path: Path, target: Path) -> None:
    partial = target.with_suffix(".db.teil")
    partial.unlink(missing_ok=True)
    source = sqlite3.connect(db_path)
    copy = sqlite3.connect(partial)
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()
    # A virus scanner or OneDrive may hold a fresh file for a moment, and Windows then refuses to rename it.
    for _ in range(20):
        try:
            partial.replace(target)
            return
        except PermissionError:
            time.sleep(0.25)
    partial.replace(target)


# backups ------------------------------------------------------------------------------------------
def backup(db_path: Path, folder: Path, today: datetime.date | None = None, keep: int = KEEP_BACKUPS) -> Path:
    """Copy the database into the folder (consistent even while ORBIT writes) and keep the newest copies."""
    today = today or datetime.date.today()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{BACKUP_PREFIX}{today.isoformat()}.db"
    _copy_database(db_path, target)
    for old in sorted(folder.glob(f"{BACKUP_PREFIX}*.db"))[:-keep]:
        old.unlink(missing_ok=True)
    return target


def last_version(db_path: Path) -> str | None:
    """The version that used this database last: None for a new one, "" from before versions were noted."""
    if not db_path.is_file():
        return None
    con = sqlite3.connect(db_path)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not tables:
            return None
        row = con.execute("SELECT value FROM about WHERE key='version'").fetchone() if "about" in tables else None
        return row[0] if row else ""
    finally:
        con.close()


def note_version(con: sqlite3.Connection, version: str) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS about (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    con.execute("INSERT OR REPLACE INTO about(key,value) VALUES('version',?)", (version,))


def copy_before_update(db_path: Path, settings: Path, folder: Path, version: str, now: datetime.datetime | None = None) -> Path | None:
    """The first start of another version changes the database. The way back is a copy from before that."""
    before = last_version(db_path)
    if before is None or before == version:
        return None
    stamp = (now or datetime.datetime.now()).strftime("%Y-%m-%d_%H-%M-%S")
    target = folder / f"{stamp} {before or 'older'}"
    target.mkdir(parents=True)
    try:
        if settings.is_file():
            shutil.copy2(settings, target / settings.name)
        # Last, because a folder counts as a copy once the database is in it.
        _copy_database(db_path, target / db_path.name)
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise
    for old in update_copies(folder)[KEEP_UPDATE_COPIES:]:
        shutil.rmtree(old, ignore_errors=True)
    return target


def update_copies(folder: Path) -> list[Path]:
    """Newest first."""
    if not folder.is_dir():
        return []
    return sorted((p for p in folder.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d \S+", p.name) and any(p.glob("*.db"))), reverse=True)


def backups(folder: Path) -> list[dict]:
    if not folder.is_dir():
        return []
    return [{"name": p.name, "size": p.stat().st_size} for p in sorted(folder.glob(f"{BACKUP_PREFIX}*.db"), reverse=True)]
