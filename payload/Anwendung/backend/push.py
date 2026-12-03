"""Web Push: ORBIT on the PC sends notifications to paired phones through Apple's or Google's push service.

The messages are encrypted for each phone; the push service only passes them on."""
from __future__ import annotations

import base64
import json
import sqlite3
from pathlib import Path
from typing import Optional

# The push services want a way to reach whoever sends; the project's public GitHub address.
CONTACT = "mailto:M7neeb@users.noreply.github.com"
TIMEOUT_S = 15


def init(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS push_subs (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "device_id INTEGER NOT NULL REFERENCES phone_devices(id) ON DELETE CASCADE, endpoint TEXT NOT NULL UNIQUE, "
                "p256dh TEXT NOT NULL, auth TEXT NOT NULL, created_at TEXT NOT NULL)")


def _key_file(folder: Path) -> Path:
    return folder / "push_vapid.pem"


def public_key(folder: Path) -> str:
    """The key phones subscribe with; made once and kept next to the database."""
    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid01
    path = _key_file(folder)
    if path.exists():
        vapid = Vapid01.from_file(str(path))
    else:
        folder.mkdir(parents=True, exist_ok=True)
        vapid = Vapid01()
        vapid.generate_keys()
        vapid.save_key(str(path))
    raw = vapid.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def subscribe(con: sqlite3.Connection, device_id: int, endpoint: str, p256dh: str, auth: str, now: str) -> None:
    con.execute("INSERT INTO push_subs(device_id, endpoint, p256dh, auth, created_at) VALUES(?,?,?,?,?) "
                "ON CONFLICT(endpoint) DO UPDATE SET device_id=excluded.device_id, p256dh=excluded.p256dh, auth=excluded.auth",
                (device_id, endpoint, p256dh, auth, now))


def has_subscribers(con: sqlite3.Connection) -> bool:
    return con.execute("SELECT 1 FROM push_subs LIMIT 1").fetchone() is not None


def send(con: sqlite3.Connection, folder: Path, payload: dict, device_id: Optional[int] = None, log=print) -> int:
    """Delivers to every subscription (or one device's); returns how many took it. Gone ones are deleted."""
    from pywebpush import WebPushException, webpush
    public_key(folder)
    rows = con.execute("SELECT * FROM push_subs" + (" WHERE device_id=?" if device_id is not None else ""),
                       (() if device_id is None else (device_id,))).fetchall()
    delivered = 0
    for row in rows:
        info = {"endpoint": row["endpoint"], "keys": {"p256dh": row["p256dh"], "auth": row["auth"]}}
        try:
            webpush(info, data=json.dumps(payload, ensure_ascii=False), vapid_private_key=str(_key_file(folder)),
                    vapid_claims={"sub": CONTACT}, timeout=TIMEOUT_S, ttl=12 * 3600)
            delivered += 1
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (404, 410):
                con.execute("DELETE FROM push_subs WHERE id=?", (row["id"],))
            else:
                log(f"Push an Gerät {row['device_id']} fehlgeschlagen: {status} {exc}")
        except Exception as exc:  # network down: try again next round
            log(f"Push an Gerät {row['device_id']} fehlgeschlagen: {type(exc).__name__}: {exc}")
    return delivered
