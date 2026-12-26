"""WebUntis: the QR text, the one-time code, and reading a timetable from a stand-in server."""
from __future__ import annotations

import base64
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "payload" / "Anwendung"
sys.path.insert(0, str(APP))
from backend import webuntis  # noqa: E402


def test_otp_rfc_vector():
    key = base64.b32encode(b"12345678901234567890").decode()
    assert webuntis.otp(key, 59) == "287082"
    assert webuntis.otp(key, 1111111109) == "081804"
    assert webuntis.otp(key.lower() + "=", 59) == "287082", "case and padding do not matter"


def test_parse_qr():
    text = "untis://setschool?url=nessa.webuntis.com&school=gym-musterstadt&user=muneeb.khan&key=JBSWY3DPEHPK3PXP&schoolNumber=4242"
    assert webuntis.parse_qr(text) == {"server": "nessa.webuntis.com", "school": "gym-musterstadt", "user": "muneeb.khan", "key": "JBSWY3DPEHPK3PXP"}
    encoded = "untis://setschool?url=https%3A%2F%2Fnessa.webuntis.com%2F&school=Gym%20Muster&user=m%C3%BCller&key=JBSWY3DPEHPK3PXP"
    assert webuntis.parse_qr(encoded) == {"server": "nessa.webuntis.com", "school": "Gym Muster", "user": "müller", "key": "JBSWY3DPEHPK3PXP"}
    for bad in ("untis://setschool?url=a.webuntis.com&school=x&user=y", "hallo", "untis://setschool?url=a.com&school=x&user=y&key=!!!"):
        with pytest.raises(webuntis.UntisError, match="incomplete"):
            webuntis.parse_qr(bad)


def test_base_url(monkeypatch):
    monkeypatch.delenv("ORBIT_UNTIS_URL", raising=False)
    assert webuntis.base_url("nessa.webuntis.com") == "https://nessa.webuntis.com/WebUntis/"
    monkeypatch.setenv("ORBIT_UNTIS_URL", "http://127.0.0.1:9/untis/WebUntis/")
    assert webuntis.base_url("nessa.webuntis.com") == "http://127.0.0.1:9/untis/WebUntis/"


# Reading the timetable from the stand-in WebUntis -------------------------------------------------
import datetime as dt  # noqa: E402

import fake_ollama  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

MONDAY = dt.date(2026, 12, 7)
KEY_CFG = {"server": "nessa.webuntis.com", "school": "gym-muster", "user": "muneeb.khan", "mode": "key", "child": None}


@pytest.fixture
def untis(monkeypatch):
    monkeypatch.setenv("ORBIT_UNTIS_URL", "http://testserver/untis/WebUntis/")
    monkeypatch.setenv("ORBIT_WEB_ALLOW_HOSTS", "testserver:80")
    fake_ollama.state["untis"] = fake_ollama.fresh_untis()
    client = TestClient(fake_ollama.app)
    monkeypatch.setattr(webuntis, "_client", lambda: client)
    yield fake_ollama.state["untis"]
    fake_ollama.state["untis"] = None


def lessons_on(found, day):
    return [x for x in found["lessons"] if x["date"] == day.isoformat()]


@pytest.mark.parametrize("int_types", [False, True])
def test_key_login_pupil(untis, int_types):
    untis["int_types"] = int_types
    untis["changes"] = {"2026-12-08 08:00": {"cancelled": True}, "2026-12-08 09:45": {"room": "301"},
                        "2026-12-09 11:30": {"teacher": "Ver", "info": "Aufgaben im Buch S. 40"}}
    found = webuntis.fetch(KEY_CFG, "JBSWY3DPEHPK3PXP", MONDAY, MONDAY + dt.timedelta(days=13))
    assert found["who"] == "Muneeb Khan" and found["children"] == []
    assert len(found["lessons"]) == 30, "three lessons on ten school days, no break duty"
    monday = lessons_on(found, MONDAY)
    assert monday[0] == {"key": str(202612071), "date": "2026-12-07", "start": "08:00", "end": "08:45", "subject": "Mathematik",
                         "room": "112", "status": None, "note": ""}
    tuesday = lessons_on(found, MONDAY + dt.timedelta(days=1))
    assert tuesday[0]["status"] == "cancelled"
    assert tuesday[1]["status"] == "changed" and tuesday[1]["room"] == "301" and tuesday[1]["note"] == "Room 301 instead of 204"
    wednesday = lessons_on(found, MONDAY + dt.timedelta(days=2))
    assert wednesday[2]["status"] == "changed" and "Aufgaben im Buch S. 40" in wednesday[2]["note"]
    assert untis["asked_for"] == {"id": 77, "type": 5 if int_types else "STUDENT"}


def test_parent_lists_children_and_uses_the_chosen_one(untis):
    untis["parent"] = True
    untis["children"] = [{"id": 501, "firstName": "Ali", "lastName": "Khan"}, {"id": 502, "firstName": "Sara", "lastName": "Khan"}]
    found = webuntis.fetch(KEY_CFG, "JBSWY3DPEHPK3PXP", MONDAY, MONDAY)
    assert found["children"] == [{"id": 501, "name": "Ali Khan"}, {"id": 502, "name": "Sara Khan"}]
    assert found["who"] == "Ali Khan" and untis["asked_for"]["id"] == 501, "the first child until another is chosen"
    found = webuntis.fetch({**KEY_CFG, "child": 502}, "JBSWY3DPEHPK3PXP", MONDAY, MONDAY)
    assert found["who"] == "Sara Khan" and untis["asked_for"] == {"id": 502, "type": "STUDENT"}


def test_password_login_and_logout(untis):
    untis["changes"] = {"2026-12-07 08:00": {"cancelled": True}, "2026-12-07 09:45": {"room": "301"}}
    found = webuntis.fetch({**KEY_CFG, "mode": "password"}, "schule123", MONDAY, MONDAY + dt.timedelta(days=1))
    monday = lessons_on(found, MONDAY)
    assert [x["subject"] for x in monday] == ["Mathematik", "Deutsch", "Englisch"]
    assert monday[0]["status"] == "cancelled" and monday[1]["note"] == "Room 301 instead of 204" and monday[1]["start"] == "09:45"
    assert untis["calls"] == ["authenticate", "getTimetable", "logout"]
    assert untis["asked_for"] == {"id": 77, "type": 5}


def test_password_parent_is_sent_to_the_qr_code(untis):
    untis["parent"] = True
    with pytest.raises(webuntis.UntisError, match="QR code"):
        webuntis.fetch({**KEY_CFG, "mode": "password"}, "schule123", MONDAY, MONDAY)
    assert untis["calls"][-1] == "logout"


def test_wrong_key_and_password(untis):
    with pytest.raises(webuntis.UntisError, match="WebUntis refuses the sign-in."):
        webuntis.fetch(KEY_CFG, "GEZDGNBVGY3TQOJQ", MONDAY, MONDAY)
    with pytest.raises(webuntis.UntisError, match="WebUntis refuses the sign-in."):
        webuntis.fetch({**KEY_CFG, "mode": "password"}, "falsch", MONDAY, MONDAY)
    with pytest.raises(webuntis.UntisError, match="this school"):
        webuntis.fetch({**KEY_CFG, "school": "andere"}, "JBSWY3DPEHPK3PXP", MONDAY, MONDAY)


def test_down(untis):
    untis["down"] = True
    with pytest.raises(webuntis.UntisError, match="WebUntis does not answer right now."):
        webuntis.fetch(KEY_CFG, "JBSWY3DPEHPK3PXP", MONDAY, MONDAY)


def test_home_network_is_refused(untis, monkeypatch):
    monkeypatch.setenv("ORBIT_UNTIS_URL", "http://192.168.1.5/WebUntis/")
    monkeypatch.setattr(webuntis, "_client", lambda: (_ for _ in ()).throw(AssertionError("no request")))
    with pytest.raises(webuntis.UntisError):
        webuntis.fetch(KEY_CFG, "JBSWY3DPEHPK3PXP", MONDAY, MONDAY)
