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

import httpx

from . import net, web


class UntisError(Exception):
    pass


INCOMPLETE = "The QR text is incomplete. Copy the whole text from the QR code."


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


TIMEOUT_S = 15.0
DOWN = "WebUntis does not answer right now."
REFUSED = "WebUntis refuses the sign-in."
PARENT_PASSWORD = "Please connect parent accounts with the QR code."
LOGIN_CODES = {-8504, -8521, -8520, -8502, -8511, -8525, -8526}
TYPES = {1: "CLASS", 2: "TEACHER", 3: "SUBJECT", 4: "ROOM", 5: "STUDENT", 12: "LEGAL_GUARDIAN", 15: "PARENT"}
PARENTS = {12, 15, "LEGAL_GUARDIAN", "PARENT"}
SKIP = {"BREAK_SUPERVISION", "OFFICE_HOUR", "OFFICE_HOUR_REGISTRATION"}


def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT_S, follow_redirects=False, verify=net.tls())


def _kind(value) -> str:
    return TYPES.get(value, str(value)) if isinstance(value, int) else str(value).upper()


def _call(client: httpx.Client, url: str, method: str, params) -> object:
    try:
        response = client.post(url, json={"id": "orbit", "method": method, "jsonrpc": "2.0", "params": params})
    except httpx.HTTPError:
        raise UntisError(DOWN) from None
    if response.status_code >= 400:
        raise UntisError(DOWN)
    try:
        data = response.json()
    except ValueError:
        raise UntisError(DOWN) from None
    error = data.get("error") if isinstance(data, dict) else None
    if error:
        code = error.get("code")
        if code in LOGIN_CODES:
            raise UntisError(REFUSED)
        if code == -8500:
            raise UntisError("WebUntis does not know this school. Check the name of the school.")
        if code == -8524:
            raise UntisError("The clock of the PC is wrong. Set it right, then the sign-in works.")
        raise UntisError(f"WebUntis reports an error ({code}).")
    if not isinstance(data, dict) or "result" not in data:
        raise UntisError(DOWN)
    return data["result"]


def _note(parts: list[str]) -> str:
    return " · ".join(p for p in parts if p)


def _from_periods(periods: list, master: dict) -> list[dict]:
    names = {kind: {e["id"]: e for e in master.get(key) or [] if isinstance(e, dict) and "id" in e}
             for kind, key in (("SUBJECT", "subjects"), ("ROOM", "rooms"), ("TEACHER", "teachers"))}
    out = []
    for period in periods:
        states = {str(x).upper() for x in period.get("is") or []}
        if states & SKIP or not period.get("startDateTime"):
            continue
        elements = {}
        for element in period.get("elements") or []:
            elements.setdefault(_kind(element.get("type")), element)
        subject = names["SUBJECT"].get((elements.get("SUBJECT") or {}).get("id"), {})
        room_el = elements.get("ROOM") or {}
        room = names["ROOM"].get(room_el.get("id"), {}).get("name", "")
        notes, changed = [], "IRREGULAR" in states
        if room_el and room_el.get("orgId", room_el.get("id")) != room_el.get("id"):
            notes.append(f"Room {room} instead of {names['ROOM'].get(room_el.get('orgId'), {}).get('name', '?')}")
            changed = True
        teacher = elements.get("TEACHER") or {}
        if teacher and teacher.get("orgId", teacher.get("id")) != teacher.get("id"):
            notes.append("Substitute")
            changed = True
        text = period.get("text") or {}
        notes += [str(text.get(k) or "").strip() for k in ("substitution", "info")]
        start, end = str(period["startDateTime"]), str(period.get("endDateTime") or period["startDateTime"])
        out.append({"key": str(period["id"]), "date": start[:10], "start": start[11:16], "end": end[11:16],
                    "subject": subject.get("longName") or subject.get("name") or str(text.get("lesson") or "Lesson"), "room": room,
                    "status": "cancelled" if "CANCELLED" in states else ("changed" if changed else None), "note": _note(notes)})
    return out


def _fetch_key(client: httpx.Client, base: str, cfg: dict, key: str, start, end) -> dict:
    import time
    url = f"{base}jsonrpc_intern.do"

    def auth():
        now = time.time()
        return {"user": cfg["user"], "otp": int(otp(key, now)), "clientTime": int(now * 1000)}
    query = f"?school={cfg['school']}&v=i2.2&m="
    data = _call(client, url + query + "getUserData2017", "getUserData2017",
                 [{"auth": auth(), "elementId": 0, "deviceOs": "AND", "deviceOsVersion": ""}])
    user = data.get("userData") or {}
    children = [{"id": c["id"], "name": f"{c.get('firstName', '')} {c.get('lastName', '')}".strip()}
                for c in user.get("children") or [] if isinstance(c, dict) and "id" in c]
    if children:
        child = next((c for c in children if c["id"] == cfg.get("child")), children[0])
        target, kind, who = child["id"], "STUDENT", child["name"]
    else:
        target, kind, who = user.get("elemId"), user.get("elemType"), user.get("displayName") or cfg["user"]
        if _kind(kind) in {"LEGAL_GUARDIAN", "PARENT"}:
            raise UntisError("WebUntis shows no child for this parent account.")
    params = {"id": target, "type": kind, "startDate": start.isoformat(), "endDate": end.isoformat(), "masterDataTimestamp": 0,
              "timetableTimestamp": 0, "timetableTimestamps": [], "auth": auth()}
    table = _call(client, url + query + "getTimetable2017", "getTimetable2017", [params])
    master = {**(data.get("masterData") or {})}
    for key_name, value in (table.get("masterData") or {}).items():
        if value:
            master[key_name] = value
    return {"who": who, "children": children, "lessons": _from_periods((table.get("timetable") or {}).get("periods") or [], master)}


def _clock(value) -> str:
    value = int(value)
    return f"{value // 100:02d}:{value % 100:02d}"


def _fetch_password(client: httpx.Client, base: str, cfg: dict, password: str, start, end) -> dict:
    url = f"{base}jsonrpc.do?school={cfg['school']}"
    data = _call(client, url, "authenticate", {"user": cfg["user"], "password": password, "client": "ORBIT"})
    try:
        if data.get("personType") in PARENTS:
            raise UntisError(PARENT_PASSWORD)
        options = {"element": {"id": data.get("personId"), "type": data.get("personType")}, "startDate": start.strftime("%Y%m%d"),
                   "endDate": end.strftime("%Y%m%d"), "showSubstText": True, "showInfo": True, "showLsText": True,
                   "subjectFields": ["id", "name", "longname"], "roomFields": ["id", "name", "longname"], "teacherFields": ["id", "name"]}
        found = _call(client, url, "getTimetable", {"options": options})
    finally:
        try:
            _call(client, url, "logout", {})
        except UntisError:
            pass
    lessons = []
    for lesson in found if isinstance(found, list) else []:
        day = str(lesson.get("date", ""))
        subject = (lesson.get("su") or [{}])[0]
        room = (lesson.get("ro") or [{}])[0]
        notes = []
        if room.get("orgname"):
            notes.append(f"Room {room.get('name', '')} instead of {room['orgname']}")
        if lesson.get("code") == "irregular" and not notes:
            notes.append("Substitute")
        notes += [str(lesson.get(k) or "").strip() for k in ("substText", "info")]
        code = lesson.get("code")
        lessons.append({"key": str(lesson.get("id")), "date": f"{day[:4]}-{day[4:6]}-{day[6:8]}", "start": _clock(lesson.get("startTime", 0)),
                        "end": _clock(lesson.get("endTime", 0)), "subject": subject.get("longname") or subject.get("name") or "Lesson",
                        "room": room.get("name", ""), "status": "cancelled" if code == "cancelled" else ("changed" if code == "irregular" or room.get("orgname") else None),
                        "note": _note(notes)})
    lessons.sort(key=lambda x: (x["date"], x["start"]))
    return {"who": cfg["user"], "children": [], "lessons": lessons}


def fetch(cfg: dict, secret: str, start, end) -> dict:
    """This range of the timetable: {"who", "children", "lessons"}. UntisError with a German reason otherwise."""
    base = base_url(cfg["server"])
    try:
        web.check_url(base)
    except web.WebError as exc:
        raise UntisError(str(exc)) from None
    with _client() as client:
        if cfg.get("mode") == "password":
            return _fetch_password(client, base, cfg, secret, start, end)
        try:
            return _fetch_key(client, base, cfg, secret, start, end)
        except (ValueError, TypeError, KeyError, AttributeError):
            raise UntisError("WebUntis sent an answer ORBIT did not expect.") from None
