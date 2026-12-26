"""Phones: pairing with a short code, device tokens, and telling the PC's own requests from those that come through Tailscale."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
from typing import Callable, Mapping, Optional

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


# Tailscale ----------------------------------------------------------------------------------------
# ORBIT stays on 127.0.0.1; "tailscale serve" puts the PC's https://<name>.<tailnet>.ts.net address in
# front of it, reachable only from the owner's own devices.
WINDOWS_EXE = r"C:\Program Files\Tailscale\tailscale.exe"
_ENABLE_URL = re.compile(r"https://login\.tailscale\.com/\S+")


def find_exe() -> Optional[str]:
    found = shutil.which("tailscale")
    if found:
        return found
    return WINDOWS_EXE if os.path.exists(WINDOWS_EXE) else None


def _run(exe: str, args: list[str]) -> tuple[int, str]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        done = subprocess.run([exe, *args], capture_output=True, text=True, timeout=20, creationflags=flags)
        return done.returncode, (done.stdout or "") + (done.stderr or "")
    except subprocess.TimeoutExpired as exc:
        # "serve" waits when HTTPS is not allowed yet and prints the page that allows it.
        out = exc.output or ""
        return 124, out if isinstance(out, str) else out.decode(errors="replace")
    except OSError as exc:
        return 127, str(exc)


def _state(**kw) -> dict:
    return {"installed": True, "running": False, "url": None, "problem": None, "enable_url": None, **kw}


def _fake() -> Optional[dict]:
    raw = os.environ.get("ORBIT_TAILSCALE_FAKE")  # tests only
    return json.loads(raw) if raw else None


# Phones reach a page on any of these. The first one gives the shortest address.
HTTPS_PORTS = (443, 8443, 10000, *range(8766, 8776))


def _serving(run: Callable) -> Optional[dict[int, str]]:
    """Which local address stands behind each HTTPS port of the Tailscale name, also those other programs set up.
    None when Tailscale does not say."""
    code, out = run(["serve", "status", "--json"])
    try:
        config = (json.loads(out) or {}) if code == 0 else None
    except ValueError:
        config = None
    if config is None:
        return None
    ports: dict[int, str] = {}
    for part in (config, *(config.get("Foreground") or {}).values()):
        ports.update({int(p): "" for p in part.get("TCP") or {}})
        for name, site in (part.get("Web") or {}).items():
            root = (site.get("Handlers") or {}).get("/") or {}
            ports[int(name.rsplit(":", 1)[1])] = root.get("Proxy") or ""
    return ports


def _behind(ports: Optional[dict[int, str]], target: str) -> Optional[int]:
    return next((p for p, address in (ports or {}).items() if address == target), None)


def _address(name: str, port: Optional[int]) -> str:
    return f"https://{name}" + (f":{port}" if port not in (None, 443) else "")


def tailscale_state(port: int, run: Optional[Callable] = None, exe: Optional[str] = "") -> dict:
    if (fake := _fake()) is not None:
        return fake
    exe = find_exe() if exe == "" else exe
    if not exe:
        return _state(installed=False, problem="missing")
    run = run or (lambda args: _run(exe, args))
    code, out = run(["status", "--json"])
    try:
        status = json.loads(out) if code == 0 else {}
    except ValueError:
        status = {}
    if status.get("BackendState") != "Running":
        return _state(problem="stopped")
    name = (status.get("Self") or {}).get("DNSName", "").rstrip(".")
    return _state(running=True, url=_address(name, _behind(_serving(run), f"http://127.0.0.1:{port}")) if name else None)


def tailscale_serve(port: int, run: Optional[Callable] = None, exe: Optional[str] = "") -> dict:
    if (fake := _fake()) is not None:
        return fake
    exe = find_exe() if exe == "" else exe
    run = run or (lambda args: _run(exe, args))
    state = tailscale_state(port, run=run, exe=exe)
    if not state["running"]:
        return state
    target, taken = f"http://127.0.0.1:{port}", _serving(run)
    if _behind(taken, target):
        return state
    # Another program may already use the address. Its entry stays as it is.
    free = next((p for p in HTTPS_PORTS if p not in taken), None) if taken is not None else None
    if free is None:
        return {**state, "problem": "failed"}
    code, out = run(["serve", "--bg", f"--https={free}", target])
    if code == 0:
        return {**state, "url": state["url"] and _address(state["url"].removeprefix("https://"), free)}
    link = _ENABLE_URL.search(out)
    if link:
        return {**state, "problem": "https_off", "enable_url": link[0]}
    return {**state, "problem": "failed"}
