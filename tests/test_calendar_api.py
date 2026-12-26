"""Outside calendars end to end: iCloud and Google on the Calendar screen and in the chat, new appointments written to iCloud."""
from __future__ import annotations

import datetime as dt
import json
import time

import pytest
from talk import say
from test_mail_api import PASSWORD, box, connect  # noqa: F401  (box is a fixture)
from test_memory_api import server, wait


def utc(day: dt.date, hour: int, minute: int = 0) -> str:
    """This machine's wall-clock time on `day`, in UTC the way iCal writes it. The tests then work in
    any time zone; the Berlin conversions themselves are checked in test_calendars.py."""
    when = dt.datetime(day.year, day.month, day.day, hour, minute).astimezone().astimezone(dt.timezone.utc)
    return f"{when:%Y%m%dT%H%M%S}Z"


def stamp(day: dt.date, hour: int) -> str:
    return "DTSTART:" + utc(day, hour)


def ics(uid: str, start: str, summary: str, *extra: str) -> dict:
    text = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Apple//DE\r\nBEGIN:VEVENT\r\nUID:" + uid + "\r\nDTSTAMP:20261101T000000Z\r\n"
            + start + "\r\nSUMMARY:" + summary + "\r\n" + "".join(e + "\r\n" for e in extra) + "END:VEVENT\r\nEND:VCALENDAR\r\n")
    return {"ics": text, "etag": f'"{uid}-1"'}


@pytest.fixture
def dav(orbit, monkeypatch, box):  # noqa: F811
    monkeypatch.setenv("ORBIT_CALDAV_URL", orbit.ollama + "/caldav")
    return box


def tomorrow() -> dt.date:
    return dt.date.today() + dt.timedelta(days=1)


def events(api):
    return api("/api/plan")[1]["events"]


def titled(api, title):
    return [e for e in events(api) if e["title"] == title]


def fake_events(orbit, cal="home"):
    return orbit.fake()["caldav"]["calendars"][cal]["events"]


def sync(api):
    status, body = api("/api/calendars/refresh", {})
    assert status == 200, body
    return body


def test_new_appointment_goes_to_icloud_with_an_alarm_once(orbit, tmp_path, dav):
    with server(orbit, tmp_path) as api:
        connect(api, dav)
        sync(api)
        reply = add(orbit, api)
        assert reply.startswith("Added as id") and "Zahnarzt" in reply and "(calendar “Privat”)" in reply
        stored = list(fake_events(orbit).values())
        assert len(stored) == 1 and "TRIGGER:-PT15M" in stored[0]["ics"] and "SUMMARY:Zahnarzt" in stored[0]["ics"]
        assert len(titled(api, "Zahnarzt")) == 1
        sync(api)
        assert len(titled(api, "Zahnarzt")) == 1, "the synced copy is the same appointment"

        added = api("/api/plan/events", {"title": "Training", "date": tomorrow().isoformat(), "time": "17:00"})[1]
        assert added["calendar_name"] == "Privat" and len(fake_events(orbit)) == 2
        quick = api("/api/plan/quick", {"kind": "event", "text": "Kino morgen 20 Uhr"})[1]
        assert quick["calendar_name"] == "Privat" and len(fake_events(orbit)) == 3


def test_outside_appointments_never_come_as_orbit_reminders(orbit, tmp_path, dav):
    soon = dt.datetime.now() + dt.timedelta(minutes=5)
    start = "DTSTART:" + utc(soon.date(), soon.hour, soon.minute)
    orbit.fake({"caldav": {"events": {"home": {"s.ics": ics("s", start, "Gleich")}}}})
    with server(orbit, tmp_path) as api:
        connect(api, dav)
        sync(api)
        assert titled(api, "Gleich")
        api("/api/plan/events", {"title": "Eigenes", "date": soon.date().isoformat(), "time": soon.strftime("%H:%M")})
        api("/api/settings/calendars", {"shown": {}, "target": None})
        api("/api/plan/events", {"title": "Nur ORBIT", "date": soon.date().isoformat(), "time": soon.strftime("%H:%M")})
        due = [d["title"] for d in api("/api/reminders/due")[1]["due"]]
        assert due == ["Nur ORBIT"], due


def test_deleted_on_the_iphone_disappears_and_a_failed_sync_keeps_rows(orbit, tmp_path, dav):
    orbit.fake({"caldav": {"events": {"home": {"a.ics": ics("a", stamp(tomorrow(), 9), "Elternabend")}}}})
    with server(orbit, tmp_path) as api:
        connect(api, dav)
        sync(api)
        assert titled(api, "Elternabend")
        orbit.fake({"caldav": {"down": True}})
        body = sync(api)
        assert titled(api, "Elternabend"), "nothing is removed when iCloud does not answer"
        assert body["problems"] and "iCloud does not answer right now." in json.dumps(body["problems"])
        orbit.fake({"caldav": {"down": False, "events": {"home": {}}}})
        sync(api)
        assert titled(api, "Elternabend") == []


def test_move_and_delete_from_the_chat(orbit, tmp_path, dav):
    with server(orbit, tmp_path) as api:
        connect(api, dav)
        sync(api)
        add(orbit, api)
        assert move(orbit, api, "Zahnarzt", time="10:00").startswith("Changed: Zahnarzt")
        day = (tomorrow() + dt.timedelta(days=1)).isoformat()
        assert (titled(api, "Zahnarzt")[0]["date"], titled(api, "Zahnarzt")[0]["time"]) == (day, "10:00")
        stored = list(fake_events(orbit).values())[0]["ics"]
        assert "DTSTART:" + utc(dt.date.fromisoformat(day), 10) in stored, "local 10:00, written in UTC"
        sync(api)
        assert (titled(api, "Zahnarzt")[0]["date"], titled(api, "Zahnarzt")[0]["time"]) == (day, "10:00")

        asked = say(orbit, api, "Delete the dentist", ("delete_item", {"kind": "event", "item": "Zahnarzt"})).ask
        assert asked["kind"] == "calendar_delete" and asked["text"].startswith("Delete “Zahnarzt”") and "“Privat”" in asked["text"]
        assert len(fake_events(orbit)) == 1, "nothing deleted before the tap"
        assert api("/api/ask", {"id": asked["id"], "yes": True})[1]["response"].startswith("Deleted")
        assert fake_events(orbit) == {} and titled(api, "Zahnarzt") == []


def test_panel_delete_asks_and_cancel_keeps_it(orbit, tmp_path, dav):
    orbit.fake({"caldav": {"events": {"home": {"a.ics": ics("a", stamp(tomorrow(), 9), "Elternabend")}}}})
    with server(orbit, tmp_path) as api:
        connect(api, dav)
        sync(api)
        row = titled(api, "Elternabend")[0]
        status, body = api(f"/api/plan/events/{row['id']}", method="DELETE")
        assert status == 409 and body["detail"]["ask"]["kind"] == "calendar_delete"
        assert api("/api/ask", {"id": body["detail"]["ask"]["id"], "yes": False})[1]["response"] == "Cancelled. The appointment stays."
        assert titled(api, "Elternabend") and fake_events(orbit)


def test_a_screen_that_asked_itself_deletes_at_once(orbit, tmp_path, dav):
    orbit.fake({"caldav": {"events": {"home": {"a.ics": ics("a", stamp(tomorrow(), 14), "Zahnarzt")}, "shared": {"f.ics": ics("f", stamp(tomorrow(), 18), "Essen")}}}})
    with server(orbit, tmp_path) as api:
        connect(api, dav)
        sync(api)
        shared, mine = titled(api, "Essen")[0], titled(api, "Zahnarzt")[0]
        assert api(f"/api/plan/events/{shared['id']}?sure=true", method="DELETE")[0] == 409, "someone else's calendar stays as it is"
        assert api(f"/api/plan/events/{mine['id']}?sure=true", method="DELETE")[0] == 200
        assert titled(api, "Zahnarzt") == []
        sync(api)
        assert titled(api, "Zahnarzt") == [] and len(titled(api, "Essen")) == 1, "gone from iCloud as well"


def test_read_only_and_series_are_not_changed(orbit, tmp_path, dav):
    orbit.fake({"caldav": {"events": {"shared": {"f.ics": ics("f", stamp(tomorrow(), 18), "Familienessen")},
                                      "home": {"t.ics": ics("t", stamp(tomorrow(), 16), "Training", "RRULE:FREQ=WEEKLY;COUNT=10")}}}})
    with server(orbit, tmp_path) as api:
        connect(api, dav)
        sync(api)
        assert len(titled(api, "Training")) >= 4
        assert "You can change this appointment in the calendar “Familie”." in move(orbit, api, "Familienessen")
        assert "“Training” repeats." in move(orbit, api, "Training")
        gone = say(orbit, api, "Delete it", ("delete_item", {"kind": "event", "item": "Familienessen"}))
        assert not gone.asks and gone.step["state"] == "failed"
        row = titled(api, "Familienessen")[0]
        assert api(f"/api/plan/events/{row['id']}", {"time": "19:00"}, method="PUT")[0] == 409
        assert api(f"/api/plan/events/{row['id']}", method="DELETE")[0] == 409
        assert "f.ics" in fake_events(orbit, "shared")


def test_icloud_down_when_adding_keeps_it_in_orbit(orbit, tmp_path, dav):
    with server(orbit, tmp_path) as api:
        connect(api, dav)
        sync(api)
        orbit.fake({"caldav": {"fail_put": True}})
        assert "(saved in ORBIT, iCloud does not answer right now)" in add(orbit, api)
        assert titled(api, "Zahnarzt")[0]["calendar"] is None
        note = "Saved only in ORBIT: iCloud does not answer right now."
        added = api("/api/plan/events", {"title": "Training", "date": tomorrow().isoformat(), "time": "17:00"})[1]
        quick = api("/api/plan/quick", {"kind": "event", "text": "Kino morgen 20 Uhr"})[1]
        assert added["note"] == note and quick["note"] == note, "the Calendar screen says so too"
        orbit.fake({"caldav": {"fail_put": False}})
        assert "note" not in api("/api/plan/events", {"title": "Lauf", "date": tomorrow().isoformat()})[1]


def test_google_calendar_through_its_ical_address(orbit, tmp_path, dav, monkeypatch):
    port = orbit.ollama.rsplit(":", 1)[1]
    monkeypatch.setenv("ORBIT_WEB_ALLOW_HOSTS", f"127.0.0.1:{port}")
    monkeypatch.setenv("ORBIT_SECRETS_FILE", str(tmp_path / "secrets.json"))
    orbit.fake({"caldav": {"ics": {"schule": ics("g1", stamp(tomorrow(), 8), "Mathe-Klausur")["ics"]}}})
    with server(orbit, tmp_path) as api:
        status, body = api("/api/calendars/google", {"name": "Schule", "url": orbit.ollama + "/ics/fehlt"})
        assert status == 400
        status, body = api("/api/calendars/google", {"name": "Schule", "url": orbit.ollama + "/ics/schule"})
        assert status == 200, body
        assert "/ics/schule" not in (tmp_path / "settings.json").read_text(), "the secret address stays out of the settings"
        sync(api)
        row = titled(api, "Mathe-Klausur")[0]
        assert row["calendar_name"] == "Schule" and row["editable"] is False
        assert api(f"/api/plan/events/{row['id']}", method="DELETE")[0] == 409
        google = [c for c in api("/api/calendars")[1]["calendars"] if c["source"] == "google"][0]
        assert api(f"/api/calendars/google/{google['n']}", method="DELETE")[0] == 200
        assert titled(api, "Mathe-Klausur") == []
        assert json.loads((tmp_path / "secrets.json").read_text()) == {}


def test_without_icloud_appointments_stay_in_orbit(orbit, tmp_path, dav):
    with server(orbit, tmp_path) as api:
        reply = add(orbit, api)
        assert reply.startswith("Added as id") and "calendar" not in reply
        assert titled(api, "Zahnarzt")[0]["calendar"] is None
        assert wait(lambda: api("/api/calendars")[1]["calendars"] == [])


def test_an_odd_icloud_answer_is_a_problem_not_a_crash(orbit, tmp_path, dav):
    orbit.fake({"caldav": {"events": {"home": {"a.ics": ics("a", stamp(tomorrow(), 14), "Zahnarzt")}}}})
    with server(orbit, tmp_path) as api:
        account = connect(api, dav)
        sync(api)
        orbit.fake({"caldav": {"garbage": True}})
        sync(api)
        assert api("/api/calendars")[1]["problems"][account["id"]]
        assert len(titled(api, "Zahnarzt")) == 1, "a failed sync keeps what was there"


def test_a_change_during_a_sync_is_not_undone(orbit, tmp_path, dav):
    import threading
    with server(orbit, tmp_path) as api:
        connect(api, dav)
        sync(api)
        orbit.fake({"caldav": {"slow": 1.5}})
        running = threading.Thread(target=sync, args=(api,))
        running.start()
        time.sleep(0.5)  # the sync has fetched nothing yet
        added = api("/api/plan/events", {"title": "Training", "date": tomorrow().isoformat(), "time": "17:00"})[1]
        assert added["calendar_name"] == "Privat"
        running.join()
        orbit.fake({"caldav": {"slow": 0}})
        assert len(titled(api, "Training")) == 1, "the sync that started before must not remove it"
        sync(api)
        assert len(titled(api, "Training")) == 1 and len(fake_events(orbit)) == 1, "and the next one keeps one copy"


def test_a_lost_answer_after_saving_makes_no_second_copy(orbit, tmp_path, dav):
    with server(orbit, tmp_path) as api:
        connect(api, dav)
        sync(api)
        orbit.fake({"caldav": {"lose_put_answer": True}})
        assert "“Privat”" in add(orbit, api)
        orbit.fake({"caldav": {"lose_put_answer": False}})
        assert len(fake_events(orbit)) == 1
        sync(api)
        rows = titled(api, "Zahnarzt")
        assert len(rows) == 1 and rows[0]["calendar_name"] == "Privat"


def test_only_the_chosen_calendar_is_changed(orbit, tmp_path, dav):
    orbit.fake({"caldav": {"events": {"work": {"k.ics": ics("k", stamp(tomorrow(), 9), "Klausur")}}}})
    with server(orbit, tmp_path) as api:
        connect(api, dav)
        sync(api)
        row = titled(api, "Klausur")[0]
        assert row["calendar_name"] == "Schule" and row["editable"] is False, "new appointments go to Privat, so Schule is only shown"
        assert "You can change this appointment in the calendar “Schule”." in move(orbit, api, "Klausur")
        assert api(f"/api/plan/events/{row['id']}", method="DELETE")[0] == 409
        assert "k.ics" in fake_events(orbit, "work")


def add(orbit, api, title="Zahnarzt", day=None, clock="15:00"):
    return say(orbit, api, f"Add {title}", ("calendar_add", {"title": title, "date": (day or tomorrow()).isoformat(), "time": clock})).result


def move(orbit, api, title, **changes):
    return say(orbit, api, f"Move {title}", ("calendar_change", {"event": title, "date": (tomorrow() + dt.timedelta(days=1)).isoformat(), **changes})).result


def test_icloud_calendars_show_in_the_calendar_and_the_chat(orbit, tmp_path, dav):
    orbit.fake({"caldav": {"events": {"home": {"a.ics": ics("a", stamp(tomorrow(), 14), "Zahnarzt", "LOCATION:Praxis")},
                                      "shared": {"f.ics": ics("f", stamp(tomorrow(), 18), "Familienessen")}}}})
    with server(orbit, tmp_path) as api:
        connect(api, dav)
        sync(api)
        listed = api("/api/calendars")[1]
        assert [(c["name"], c["source"], c["writable"], c["shown"]) for c in listed["calendars"]] == [
            ("Privat", "icloud", True, True), ("Schule", "icloud", True, True), ("Familie", "icloud", False, True)]
        assert listed["target"] == listed["calendars"][0]["id"], "new appointments go to the first iCloud calendar"
        zahnarzt = titled(api, "Zahnarzt")
        assert len(zahnarzt) == 1 and (zahnarzt[0]["date"], zahnarzt[0]["time"], zahnarzt[0]["place"]) == (tomorrow().isoformat(), "14:00", "Praxis")
        assert zahnarzt[0]["calendar_name"] == "Privat" and zahnarzt[0]["color"] == "#34AADC" and zahnarzt[0]["editable"] is True
        assert titled(api, "Familienessen")[0]["editable"] is False
        day = tomorrow().isoformat()
        assert "14:00: Zahnarzt, at Praxis" in say(orbit, api, "What is on tomorrow?", ("calendar_list", {"from": day, "to": day})).result

        shown = {c["id"]: c["id"] != listed["calendars"][2]["id"] for c in listed["calendars"]}
        assert api("/api/settings/calendars", {"shown": shown, "target": listed["target"]})[0] == 200
        sync(api)
        assert titled(api, "Familienessen") == [], "a hidden calendar leaves the screen"
        sync(api)
        assert len(titled(api, "Zahnarzt")) == 1, "syncing twice adds nothing"
