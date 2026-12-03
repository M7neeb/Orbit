"""Phones: pairing with a short code, device tokens, and telling the PC's own requests from those that come through Tailscale."""
from __future__ import annotations

import datetime as dt
import hashlib
import secrets
import sqlite3
from typing import Mapping, Optional

CODE_VALID = dt.timedelta(minutes=10)
CODE_TRIES = 5
COOKIE = "orbit_device"
COOKIE_DAYS = 400
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}


def init(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS phone_devices (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, "
                "token_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, last_seen TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS phone_pairing (code TEXT NOT NULL, expires_at TEXT NOT NULL, tries INTEGER NOT NULL DEFAULT 0)")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _iso(t: dt.datetime) -> str:
    return t.isoformat(timespec="seconds")


def new_code(con: sqlite3.Connection, now: dt.datetime) -> str:
    """One code at a time: a new one replaces the old."""
    code = f"{secrets.randbelow(10**6):06d}"
    con.execute("DELETE FROM phone_pairing")
    con.execute("INSERT INTO phone_pairing(code, expires_at) VALUES(?,?)", (code, _iso(now + CODE_VALID)))
    return code


def current_code(con: sqlite3.Connection, now: dt.datetime) -> Optional[dict]:
    row = con.execute("SELECT * FROM phone_pairing").fetchone()
    if not row or row["expires_at"] <= _iso(now) or row["tries"] >= CODE_TRIES:
        return None
    return {"code": row["code"], "expires_at": row["expires_at"]}


def pair(con: sqlite3.Connection, code: str, name: str, now: dt.datetime) -> Optional[str]:
    """The new device's token, or None. Wrong codes count; the fifth ends the code."""
    current = current_code(con, now)
    if not current:
        return None
    if not secrets.compare_digest(str(code).strip(), current["code"]):
        con.execute("UPDATE phone_pairing SET tries=tries+1")
        return None
    con.execute("DELETE FROM phone_pairing")
    token = secrets.token_urlsafe(32)
    con.execute("INSERT INTO phone_devices(name, token_hash, created_at, last_seen) VALUES(?,?,?,?)",
                ((name or "").strip()[:60] or "Handy", _hash(token), _iso(now), _iso(now)))
    return token


def device_for(con: sqlite3.Connection, token: Optional[str], now: dt.datetime) -> Optional[sqlite3.Row]:
    if not token:
        return None
    row = con.execute("SELECT * FROM phone_devices WHERE token_hash=?", (_hash(token),)).fetchone()
    if row and (not row["last_seen"] or row["last_seen"] < _iso(now - dt.timedelta(minutes=1))):
        con.execute("UPDATE phone_devices SET last_seen=? WHERE id=?", (_iso(now), row["id"]))
    return row


def devices(con: sqlite3.Connection) -> list[dict]:
    return [{k: r[k] for k in ("id", "name", "created_at", "last_seen")}
            for r in con.execute("SELECT * FROM phone_devices ORDER BY created_at")]


def remove(con: sqlite3.Connection, device_id: int) -> bool:
    return con.execute("DELETE FROM phone_devices WHERE id=?", (device_id,)).rowcount > 0


def is_remote(host: str, headers: Mapping[str, str]) -> bool:
    """Only requests addressed to the PC itself count as local. Tailscale's address, a forwarded request
    or a missing host all need a paired phone."""
    if any(k.lower() == "x-forwarded-for" for k in headers):
        return True
    name = (host or "").strip().lower()
    if name.startswith("["):
        name = name.split("]")[0] + "]"
    else:
        name = name.split(":")[0]
    return name not in LOCAL_HOSTS
