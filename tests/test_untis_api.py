"""WebUntis in ORBIT: setup with the QR text, lessons under Termine, the chat, and one notice per change."""
from __future__ import annotations

import datetime as dt
import json

import pytest
from test_memory_api import server, wait
from test_phone_api import PHONE, ask, pair

QR = "untis://setschool?url=nessa.webuntis.com&school=gym-muster&user=muneeb.khan&key=JBSWY3DPEHPK3PXP"


@pytest.fixture
def untis(orbit, tmp_path, monkeypatch):
    port = orbit.ollama.rsplit(":", 1)[1]
    monkeypatch.setenv("ORBIT_UNTIS_URL", orbit.ollama + "/untis/WebUntis/")
    monkeypatch.setenv("ORBIT_WEB_ALLOW_HOSTS", f"127.0.0.1:{port}")
    monkeypatch.setenv("ORBIT_SECRETS_FILE", str(tmp_path / "secrets.json"))
    monkeypatch.setenv("ORBIT_UNTIS_MIN_GAP_S", "0")
    orbit.fake({"reset": True, "loaded": []})
    orbit.fake({"untis": {"weekend": True}})
    yield orbit
    orbit.fake({"reset": True, "loaded": []})


def today() -> dt.date:
    return dt.date.today()


def change(orbit, day: dt.date, begin: str, **what):
    changes = orbit.fake()["untis"]["changes"]
    changes[f"{day.isoformat()} {begin}"] = what
    orbit.fake({"untis": {**orbit.fake()["untis"], "changes": changes}})


def lessons(api, day: dt.date):
    return [e for e in api("/api/plan")[1]["events"] if e["date"] == day.isoformat() and e["calendar"] == "untis"]


def set_up(api, **body):
    status, answer = api("/api/untis", {"qr": QR, **body})
    assert status == 200, answer
    return answer


def test_setup_with_qr_shows_lessons_in_termine(untis, tmp_path):
    with server(untis, tmp_path) as api:
        assert api("/api/untis")[1]["set_up"] is False
        answer = set_up(api)
        assert answer["set_up"] and answer["who"] == "Muneeb Khan" and answer["problem"] is None
        tomorrow = lessons(api, today() + dt.timedelta(days=1))
        assert [(e["title"], e["time"], e["end_time"], e["place"]) for e in tomorrow] == [
            ("Mathematik", "08:00", "08:45", "Raum 112"), ("Deutsch", "09:45", "10:30", "Raum 204"), ("Englisch", "11:30", "12:15", "Raum 112")]
        assert all(e["calendar_name"] == "Stundenplan" and e["editable"] is False for e in tomorrow)
        assert "Stundenplan" in [c["name"] for c in api("/api/calendars")[1]["calendars"]]
        assert "JBSWY3DPEHPK3PXP" not in json.dumps(api("/api/untis")[1]) + (tmp_path / "settings.json").read_text(encoding="utf-8")
        assert "JBSWY3DPEHPK3PXP" in (tmp_path / "secrets.json").read_text(encoding="utf-8")
        builtin = api("/api/skills")[1]["builtin"]
        assert builtin[0]["id"] == "untis" and builtin[0]["set_up"] and "Verbindet sich mit nessa.webuntis.com." in builtin[0]["consent"]


def test_bad_setups(untis, tmp_path):
    with server(untis, tmp_path) as api:
        status, body = api("/api/untis", {"qr": "untis://setschool?url=x"})
        assert status == 400 and "unvollständig" in body["detail"]
        status, body = api("/api/untis", {"qr": QR.replace("JBSWY3DPEHPK3PXP", "GEZDGNBVGY3TQOJQ")})
        assert status == 400 and body["detail"] == "WebUntis lehnt die Anmeldung ab."
        assert api("/api/untis")[1]["set_up"] is False
        status, body = api("/api/untis", {"server": "nessa.webuntis.com", "school": "gym-muster", "user": "muneeb.khan", "password": "schule123"})
        assert status == 200 and body["mode"] == "password"


def test_chat_answers_from_the_timetable(untis, tmp_path):
    tomorrow = today() + dt.timedelta(days=1)
    change(untis, tomorrow, "08:00", cancelled=True)
    with server(untis, tmp_path) as api:
        set_up(api)
        reply = api("/api/chat", {"message": "Was habe ich morgen?"})[1]["response"]
        assert "Mathematik – fällt aus" in reply and "Deutsch (Raum 204)" in reply
        api("/api/chat", {"message": "Wie heißt die Hauptstadt von Peru?"})
        prompt = [p for p in untis.fake()["prompts"] if p.startswith("Du bist ORBIT")][-1]
        assert "Stundenplan heute und morgen:" in prompt and "Mathematik – fällt aus" in prompt
        assert "Termine in den nächsten 30 Tagen:" not in prompt or "Englisch" not in prompt.split("Termine in den nächsten 30 Tagen:")[1].split("Stundenplan")[0]


def test_first_sync_sends_nothing(untis, tmp_path):
    change(untis, today(), "08:00", cancelled=True)
    with server(untis, tmp_path) as api:
        set_up(api)
        assert [d for d in api("/api/reminders/due")[1]["due"] if d["kind"] == "untis"] == []
        assert untis.fake()["pushes"] == []


def test_change_today_sends_one_notice(untis, tmp_path):
    tomorrow = today() + dt.timedelta(days=1)
    with server(untis, tmp_path) as api:
        set_up(api)
        change(untis, tomorrow, "08:00", cancelled=True)
        change(untis, today(), "09:45", room="301")
        change(untis, today() + dt.timedelta(days=3), "11:30", cancelled=True)
        assert api("/api/untis/refresh", {})[1]["fetched"] is True
        due = [d for d in api("/api/reminders/due")[1]["due"] if d["kind"] == "untis"]
        assert len(due) == 1 and due[0]["title"] == "Stundenplan geändert"
        assert "Mathematik morgen 08:00 fällt aus" in due[0]["text"]
        assert "Deutsch heute 09:45 in Raum 301 statt 204" in due[0]["text"]
        assert "Englisch" not in due[0]["text"], "only today and tomorrow"
        api("/api/untis/refresh", {})
        assert len([d for d in api("/api/reminders/due")[1]["due"] if d["kind"] == "untis"]) == 1, "nothing new, no new notice"
        assert api("/api/reminders/shown", {"items": [{"kind": "untis", "id": due[0]["id"]}]})[0] == 200
        assert [d for d in api("/api/reminders/due")[1]["due"] if d["kind"] == "untis"] == []
        cancelled = lessons(api, tomorrow)[0]
        assert cancelled["status"] == "cancelled" and lessons(api, today())[1]["status"] == "changed"
        assert lessons(api, today())[1]["info"] == "Raum 301 statt 204"


def test_down_keeps_lessons(untis, tmp_path):
    with server(untis, tmp_path) as api:
        set_up(api)
        before = len(lessons(api, today()))
        untis.fake({"untis": {**untis.fake()["untis"], "down": True}})
        api("/api/untis/refresh", {})
        assert api("/api/untis")[1]["problem"] == "WebUntis antwortet gerade nicht."
        assert len(lessons(api, today())) == before == 3
        assert [d for d in api("/api/reminders/due")[1]["due"] if d["kind"] == "untis"] == []
        untis.fake({"untis": {**untis.fake()["untis"], "down": False}})
        api("/api/untis/refresh", {})
        assert api("/api/untis")[1]["problem"] is None


def test_manual_refresh_is_throttled(untis, tmp_path, monkeypatch):
    monkeypatch.setenv("ORBIT_UNTIS_MIN_GAP_S", "60")
    with server(untis, tmp_path) as api:
        set_up(api)
        calls = len(untis.fake()["untis"]["calls"])
        assert api("/api/untis/refresh", {})[1]["fetched"] is False
        assert len(untis.fake()["untis"]["calls"]) == calls


def test_remove_untis(untis, tmp_path):
    with server(untis, tmp_path) as api:
        set_up(api)
        assert api("/api/untis", method="DELETE")[0] == 200
        assert lessons(api, today()) == [] and api("/api/untis")[1]["set_up"] is False
        assert "JBSWY3DPEHPK3PXP" not in (tmp_path / "secrets.json").read_text(encoding="utf-8")
        assert "Stundenplan" not in [c["name"] for c in api("/api/calendars")[1]["calendars"]]


def test_parent_child_choice(untis, tmp_path):
    untis.fake({"untis": {**untis.fake()["untis"], "parent": True,
                          "children": [{"id": 501, "firstName": "Ali", "lastName": "Khan"}, {"id": 502, "firstName": "Sara", "lastName": "Khan"}]}})
    with server(untis, tmp_path) as api:
        answer = set_up(api)
        assert answer["who"] == "Ali Khan" and [c["name"] for c in answer["children"]] == ["Ali Khan", "Sara Khan"]
        answer = api("/api/untis", {"child": 502})[1]
        assert answer["who"] == "Sara Khan" and answer["child"] == 502
        assert untis.fake()["untis"]["asked_for"]["id"] == 502


def test_phone_cannot_set_up(untis, tmp_path):
    with server(untis, tmp_path) as api:
        cookie = pair(api)
        assert ask(api, "/api/untis", {"qr": QR}, host=PHONE, cookie=cookie)[0] == 403
        assert ask(api, "/api/untis", host=PHONE, cookie=cookie)[0] == 200
        set_up(api)
        assert ask(api, "/api/untis", None, method="DELETE", host=PHONE, cookie=cookie)[0] == 403
        assert ask(api, "/api/untis/refresh", {}, host=PHONE, cookie=cookie)[0] == 200


def test_loop_picks_up_after_restart(untis, tmp_path):
    with server(untis, tmp_path) as api:
        set_up(api)
    with server(untis, tmp_path) as api:
        wait(lambda: lessons(api, today()))
        assert api("/api/untis")[1]["set_up"]


def test_hidden_timetable_sends_no_notices(untis, tmp_path):
    with server(untis, tmp_path) as api:
        set_up(api)
        assert api("/api/settings/calendars", {"shown": {"untis": False}})[0] == 200
        assert lessons(api, today()) == []
        change(untis, today(), "09:45", room="301")
        api("/api/untis/refresh", {})
        api("/api/untis/refresh", {})
        assert [d for d in api("/api/reminders/due")[1]["due"] if d["kind"] == "untis"] == []
        assert lessons(api, today()) == []
