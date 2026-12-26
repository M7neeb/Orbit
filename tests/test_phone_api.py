"""Phones reach ORBIT through Tailscale: everything not addressed to the PC itself needs a paired phone."""
from __future__ import annotations

import gzip
import json
import urllib.error
import urllib.request

from test_memory_api import server

PHONE = "pc.tail1.ts.net"


def ask(api, path, body=None, method=None, host=None, cookie=None):
    """Like api(), but can pretend to come through Tailscale. Returns (status, json, headers)."""
    headers = {"Content-Type": "application/json"}
    if host:
        headers["Host"] = host
    if cookie:
        headers["Cookie"] = cookie
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(api.url + path, data=data, headers=headers, method=method or ("POST" if data else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if r.headers.get_content_type() == "application/json" else raw), r.headers
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null"), e.headers


def pair(api, name="iPhone"):
    code = api("/api/phone/code", {})[1]["code"]
    status, body, headers = ask(api, "/api/phone/pair", {"code": code, "name": name}, host=PHONE)
    assert status == 200, body
    cookie = headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie.replace("Strict", "strict")
    return cookie.split(";")[0]


def test_remote_needs_pairing(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        assert ask(api, "/api/plan", host=PHONE)[:2] == (401, {"detail": "Not paired"})
        assert ask(api, "/api/plan")[0] == 200, "the PC itself needs nothing"
        assert ask(api, "/api/plan", host="127.0.0.1:1", cookie=None)[0] == 200
        assert ask(api, "/", host=PHONE)[0] == 200
        assert ask(api, "/static/fonts/OFL.txt", host=PHONE)[0] in (200, 404)
        assert ask(api, "/api/phone/me", host=PHONE)[1] == {"remote": True, "paired": False, "name": None}
        assert ask(api, "/api/phone/me")[1] == {"remote": False, "paired": False, "name": None}
        assert ask(api, "/api/plan", host=PHONE, cookie="orbit_device=made-up")[0] == 401


def test_pairing_flow_survives_a_restart(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        code = api("/api/phone/code", {})[1]["code"]
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            status, body, _ = ask(api, "/api/phone/pair", {"code": wrong, "name": "x"}, host=PHONE)
            assert (status, body) == (400, {"detail": "The code is wrong or no longer valid."})
        assert ask(api, "/api/phone/pair", {"code": code, "name": "x"}, host=PHONE)[0] == 400, "five wrong tries end the code"
        cookie = pair(api)
        assert ask(api, "/api/plan", host=PHONE, cookie=cookie)[0] == 200
        assert ask(api, "/api/phone/me", host=PHONE, cookie=cookie)[1] == {"remote": True, "paired": True, "name": "iPhone"}
        devices = api("/api/phone")[1]["devices"]
        assert [d["name"] for d in devices] == ["iPhone"] and devices[0]["last_seen"]
        assert "token" not in json.dumps(api("/api/phone")[1]).lower()
    with server(orbit, tmp_path) as api:
        assert ask(api, "/api/plan", host=PHONE, cookie=cookie)[0] == 200


def test_removed_phone_is_refused_at_once(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        cookie = pair(api)
        device = api("/api/phone")[1]["devices"][0]
        assert api(f"/api/phone/devices/{device['id']}", method="DELETE")[0] == 200
        assert ask(api, "/api/plan", host=PHONE, cookie=cookie)[0] == 401


def test_phone_cannot_manage_phones(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        cookie = pair(api)
        assert ask(api, "/api/phone", host=PHONE, cookie=cookie)[0] == 403
        assert ask(api, "/api/phone/code", {}, host=PHONE, cookie=cookie)[0] == 403
        assert ask(api, "/api/phone/devices/1", method="DELETE", host=PHONE, cookie=cookie)[0] == 403


def test_connect_shows_address_code_and_qr(orbit, tmp_path, monkeypatch):
    fake = {"installed": True, "running": True, "url": "https://orbit-pc.tail1a2b.ts.net", "problem": None, "enable_url": None}
    monkeypatch.setenv("ORBIT_TAILSCALE_FAKE", json.dumps(fake))
    with server(orbit, tmp_path) as api:
        found = api("/api/phone/connect", {})[1]
        assert found["tailscale"] == fake and len(found["pairing"]["code"]) == 6
        assert api("/api/phone")[1]["tailscale"] == fake
        status, svg, headers = ask(api, "/api/phone/qr.svg")
        assert status == 200 and headers.get_content_type() == "image/svg+xml" and b"<svg" in svg
        cookie = pair(api)
        assert ask(api, "/api/phone/connect", {}, host=PHONE, cookie=cookie)[0] == 403


def fetched(api, path, **headers):
    req = urllib.request.Request(api.url + path, headers={k.replace("_", "-"): v for k, v in headers.items()})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def test_long_lists_are_sent_only_when_they_changed(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        api("/api/plan/tasks", {"title": "Learn chapter 4"})
        for path in ("/api/plan", "/api/brain"):
            status, body, headers = fetched(api, path)
            assert status == 200 and b"Learn chapter 4" in body
            assert fetched(api, path, If_None_Match=headers["ETag"])[:2] == (304, b"")
            api("/api/plan/tasks", {"title": f"Added before {path}"})
            status, body, now = fetched(api, path, If_None_Match=headers["ETag"])
            assert status == 200 and f"Added before {path}".encode() in body and now["ETag"] != headers["ETag"]


def test_a_phone_gets_packed_answers(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        for n in range(30):
            api("/api/plan/notes", {"title": f"Note {n}", "body": "Grüße aus Köln. " * 20})
        cookie = pair(api)
        here = fetched(api, "/api/plan", Accept_Encoding="gzip")
        assert here[2]["Content-Encoding"] is None, "packing for this PC only costs time"
        there = fetched(api, "/api/plan", Host=PHONE, Cookie=cookie, Accept_Encoding="gzip, br")
        assert there[2]["Content-Encoding"] == "gzip" and int(there[2]["Content-Length"]) == len(there[1]) < len(here[1]) / 5
        assert json.loads(gzip.decompress(there[1])) == json.loads(here[1])
        assert fetched(api, "/api/plan", Host=PHONE, Cookie=cookie)[1] == here[1], "only when the phone can unpack it"
        assert fetched(api, "/api/plan", Host=PHONE, Cookie=cookie, Accept_Encoding="gzip", If_None_Match=there[2]["ETag"])[0] == 304
        page = fetched(api, "/static/next/app.js", Host=PHONE, Accept_Encoding="gzip")
        assert gzip.decompress(page[1]) == fetched(api, "/static/next/app.js")[1]
        assert fetched(api, "/api/plan", Host=PHONE, Accept_Encoding="gzip")[0] == 401, "still only for paired phones"
