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
import sqlite3
from pathlib import Path

try:
    import numpy as np
except ImportError:  # older installs updated without the new requirements
    np = None

EMBED_MODEL = "bge-m3"
BACKUP_PREFIX = "ORBIT_Sicherung_"
KEEP_BACKUPS = 14
SAME_FACT = 0.9  # a new fact this close to an old one replaces it
FORGET_MATCH = 0.6
FACT_MATCH = 0.3
MESSAGE_MATCH = 0.55
ALL_FACTS_UP_TO = 40  # with few facts ORBIT simply reads all of them
LEARN_MARKER = "ORBIT-Langzeitgedächtnis"

LEARN_PROMPT = f"""{LEARN_MARKER}. Lies den letzten Austausch zwischen Nutzer und ORBIT.
Schreibe nur Dinge auf, die über dieses Gespräch hinaus wichtig bleiben: Fakten über den Nutzer, seine Pläne,
Termine, Vorlieben, Menschen, Projekte, Geräte. Keine Fragen, keine allgemeinen Informationen, nichts, was
ORBIT selbst gesagt hat, wenn der Nutzer es nicht bestätigt hat. Jeder Eintrag ist ein kurzer Satz über den
Nutzer in der dritten Person ("Der Nutzer ..."), mit Datum, wenn eines genannt wurde.
Antworte nur mit JSON: {{"fakten": ["..."]}}. Gibt es nichts, dann {{"fakten": []}}."""

_REMEMBER = re.compile(r"^\s*(?:orbit[,:]?\s+)?(?:bitte\s+)?merke?\s+dir(?:\s+bitte)?\s*[,:]?\s*(?:dass\s+)?(?P<what>.+)$", re.I | re.S)
_FORGET = re.compile(r"^\s*(?:orbit[,:]?\s+)?(?:bitte\s+)?vergiss(?:\s+bitte)?\s*[,:]?\s*(?:dass\s+|alles\s+über\s+|was\s+)?(?P<what>.+)$", re.I | re.S)
_WORD = re.compile(r"\w{3,}", re.U)
_STOP = {"der", "die", "das", "und", "ist", "ich", "mir", "mich", "mein", "meine", "dass", "habe", "hat", "ein", "eine",
         "einen", "nutzer", "nicht", "mit", "für", "von", "auf", "bin", "sind", "wie", "was", "the", "and"}


def init(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS memories (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, "
                "source TEXT NOT NULL, conversation_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, "
                "vector BLOB, vector_model TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS message_vectors (message_id INTEGER PRIMARY KEY, vector BLOB NOT NULL, "
                "vector_model TEXT NOT NULL)")
    if "forgotten" not in {row[1] for row in con.execute("PRAGMA table_info(messages)")}:
        # Forgotten messages stay in the chat history but are never brought back as memory.
        con.execute("ALTER TABLE messages ADD COLUMN forgotten INTEGER NOT NULL DEFAULT 0")


# commands -----------------------------------------------------------------------------------------
def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().rstrip(".!").strip()


def remember_command(message: str) -> str | None:
    match = _REMEMBER.match(message)
    return _clean(match["what"]) or None if match else None


def forget_command(message: str) -> str | None:
    match = _FORGET.match(message)
    return _clean(match["what"]) or None if match else None


def parse_facts(answer: str) -> list[str]:
    try:
        data = json.loads(answer)
    except (json.JSONDecodeError, TypeError):
        return []
    facts = data.get("fakten") if isinstance(data, dict) else None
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


# backups ------------------------------------------------------------------------------------------
def backup(db_path: Path, folder: Path, today: datetime.date | None = None, keep: int = KEEP_BACKUPS) -> Path:
    """Copy the database into the folder (consistent even while ORBIT writes) and keep the newest copies."""
    today = today or datetime.date.today()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{BACKUP_PREFIX}{today.isoformat()}.db"
    partial = target.with_suffix(".db.teil")
    partial.unlink(missing_ok=True)
    source = sqlite3.connect(db_path)
    copy = sqlite3.connect(partial)
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()
    partial.replace(target)
    for old in sorted(folder.glob(f"{BACKUP_PREFIX}*.db"))[:-keep]:
        old.unlink(missing_ok=True)
    return target


def backups(folder: Path) -> list[dict]:
    if not folder.is_dir():
        return []
    return [{"name": p.name, "size": p.stat().st_size} for p in sorted(folder.glob(f"{BACKUP_PREFIX}*.db"), reverse=True)]
