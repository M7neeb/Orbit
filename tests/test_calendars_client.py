"""CalDAV against the fake iCloud server, and the Google iCal address through the web guard."""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "payload" / "Anwendung"))
from backend import calendars  # noqa: E402

USER, PASSWORD = "muneeb@icloud.com", "abcd-efgh-ijkl-mnop"
START, END = dt.date(2026, 12, 1), dt.date(2026, 12, 31)
EVENT = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Apple//DE\r\nBEGIN:VEVENT\r\nUID:ev-1\r\nDTSTAMP:20261101T000000Z\r\n"
         "DTSTART:20261207T140000Z\r\nDTEND:20261207T150000Z\r\nSUMMARY:Zahnarzt\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")


@pytest.fixture
def dav(orbit, monkeypatch):
    monkeypatch.setenv("ORBIT_CALDAV_URL", orbit.ollama + "/caldav")
    orbit.fake({"reset": True, "loaded": []})
    yield orbit
    orbit.fake({"reset": True, "loaded": []})


def test_discover_lists_event_calendars(dav):
    found = calendars.discover(USER, PASSWORD)
    assert [(c["name"], c["color"], c["writable"]) for c in found] == [("Privat", "#34AADC", True), ("Schule", "#FF2968", True), ("Familie", "#FFCC00", False)]
    assert found[0]["href"] == dav.ollama + "/caldav/p1/calendars/home/"


def test_wrong_password(dav):
    with pytest.raises(calendars.CalendarError) as err:
        calendars.discover(USER, "falsch")
    assert str(err.value) == "iCloud refuses the sign-in. Check the app password."


def test_server_down(dav):
    dav.fake({"caldav": {"down": True}})
    with pytest.raises(calendars.CalendarError) as err:
        calendars.discover(USER, PASSWORD)
    assert str(err.value) == "iCloud does not answer right now."


def test_fetch_put_move_delete(dav):
    dav.fake({"caldav": {"events": {"home": {"ev-1.ics": {"ics": EVENT, "etag": '"e1"'}}}}})
    home = calendars.discover(USER, PASSWORD)[0]["href"]
    got = calendars.fetch_events(home, USER, PASSWORD, START, END)
    assert [(g["uid"], g["title"], g["href"], g["etag"]) for g in got] == [("ev-1", "Zahnarzt", home + "ev-1.ics", '"e1"')]

    href = calendars.event_href(home, "orbit-7")
    etag = calendars.put_event(href, USER, PASSWORD, calendars.make_ics("orbit-7", "Training", "2026-12-09", "17:00", "", 15, "07:30"))
    assert etag and dav.fake()["caldav"]["calendars"]["home"]["events"]["orbit-7.ics"]["etag"] == etag
    with pytest.raises(calendars.CalendarError):
        calendars.put_event(href, USER, PASSWORD, calendars.make_ics("orbit-7", "Doppelt", "2026-12-09", "17:00", "", 15, "07:30"))

    text, etag = calendars.get_event(href, USER, PASSWORD)
    new_etag = calendars.put_event(href, USER, PASSWORD, calendars.moved_ics(text, "2026-12-10", "18:00"), etag)
    assert new_etag != etag
    with pytest.raises(calendars.CalendarError) as err:
        calendars.put_event(href, USER, PASSWORD, text, etag)
    assert "in the meantime" in str(err.value), "a stale ETag is refused"
    moved = [g for g in calendars.fetch_events(home, USER, PASSWORD, START, END) if g["uid"] == "orbit-7"]
    assert (moved[0]["date"], moved[0]["time"]) == ("2026-12-10", "18:00")

    calendars.delete_event(href, USER, PASSWORD, new_etag)
    assert "orbit-7.ics" not in dav.fake()["caldav"]["calendars"]["home"]["events"]


def test_read_only_calendar_refuses(dav):
    shared = calendars.discover(USER, PASSWORD)[2]["href"]
    with pytest.raises(calendars.CalendarError):
        calendars.put_event(calendars.event_href(shared, "x"), USER, PASSWORD, EVENT)


def test_google_ics_address(dav, monkeypatch):
    port = dav.ollama.rsplit(":", 1)[1]
    dav.fake({"caldav": {"ics": {"privat": EVENT}}})
    with pytest.raises(calendars.CalendarError):
        calendars.read_ics_url(dav.ollama + "/ics/privat"), "the home-network guard applies"
    monkeypatch.setenv("ORBIT_WEB_ALLOW_HOSTS", f"127.0.0.1:{port}")
    assert "Zahnarzt" in calendars.read_ics_url(dav.ollama + "/ics/privat")
    with pytest.raises(calendars.CalendarError):
        calendars.read_ics_url(dav.ollama + "/ics/fehlt")
    assert calendars.ics_address(" webcal://calendar.google.com/calendar/ical/x/private-y/basic.ics ") == \
        "https://calendar.google.com/calendar/ical/x/private-y/basic.ics"


def test_deleting_what_is_already_gone_is_fine(dav):
    home = calendars.discover(USER, PASSWORD)[0]["href"]
    href = calendars.event_href(home, "weg")
    calendars.delete_event(href, USER, PASSWORD)  # deleted on the iPhone already: nothing left to do
    with pytest.raises(calendars.GoneError) as err:
        calendars.get_event(href, USER, PASSWORD)
    assert str(err.value) == "This appointment no longer exists in iCloud."
