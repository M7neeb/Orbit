"""WebUntis: the school timetable. Login with the key from the profile QR code (or user and password),
read this week and next, log out again."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import struct
from urllib.parse import parse_qs, urlsplit


class UntisError(Exception):
    pass


INCOMPLETE = "Der QR-Text ist unvollständig. Kopier bitte den ganzen Text aus dem QR-Code."


def otp(key: str, at: float) -> str:
    """The six-digit code WebUntis expects (TOTP, 30 seconds, SHA-1)."""
    secret = key.strip().replace(" ", "").upper().rstrip("=")
    secret = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(secret, struct.pack(">Q", int(at) // 30), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{code % 1_000_000:06d}"


def parse_qr(text: str) -> dict:
    text = (text or "").strip()
    if not text.lower().startswith("untis://"):
        raise UntisError(INCOMPLETE)
    query = parse_qs(urlsplit(text).query)
    found = {name: (query.get(name) or [""])[0].strip() for name in ("url", "school", "user", "key")}
    server = found["url"]
    if "://" in server:
        server = urlsplit(server).hostname or ""
    server = server.strip("/").lower()
    key = found["key"].replace(" ", "").upper()
    if not (server and found["school"] and found["user"] and re.fullmatch(r"[A-Z2-7]+=*", key or "-")):
        raise UntisError(INCOMPLETE)
    return {"server": server, "school": found["school"], "user": found["user"], "key": key}


def base_url(server: str) -> str:
    # Only for the tests, whose stand-in WebUntis runs on this machine.
    return os.environ.get("ORBIT_UNTIS_URL") or f"https://{server}/WebUntis/"
