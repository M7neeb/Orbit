"""Calendars: reading iCal text from iCloud and Google, and writing ORBIT's own appointments for iCloud."""
from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import calendars  # noqa: E402

BERLIN = ZoneInfo("Europe/Berlin")


def ics(*events: str) -> str:
    return "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//DE\r\n" + "".join(events) + "END:VCALENDAR\r\n"


def event(uid: str, start: str, *extra: str, summary: str = "Zahnarzt") -> str:
    return ("BEGIN:VEVENT\r\nUID:" + uid + "\r\nDTSTAMP:20261101T000000Z\r\n" + start + "\r\nSUMMARY:" + summary + "\r\n"
            + "".join(line + "\r\n" for line in extra) + "END:VEVENT\r\n")


WINDOW = (date(2026, 12, 1), date(2026, 12, 31))


class Parse(unittest.TestCase):
    def parse(self, text):
        return calendars.parse_ics(text, *WINDOW, tz=BERLIN)

    def test_local_time_with_tzid(self):
        got = self.parse(ics(event("a", "DTSTART;TZID=Europe/Berlin:20261207T150000", "LOCATION:Praxis Dr. Weiß")))
        self.assertEqual(got, [{"key": "a", "uid": "a", "title": "Zahnarzt", "date": "2026-12-07", "time": "15:00",
                                "place": "Praxis Dr. Weiß", "recurring": False}])

    def test_utc_becomes_local(self):
        got = self.parse(ics(event("b", "DTSTART:20261207T140000Z")))
        self.assertEqual((got[0]["date"], got[0]["time"]), ("2026-12-07", "15:00"))
        late = self.parse(ics(event("c", "DTSTART:20261207T233000Z")))
        self.assertEqual((late[0]["date"], late[0]["time"]), ("2026-12-08", "00:30"), "the local day counts")

    def test_all_day(self):
        got = self.parse(ics(event("d", "DTSTART;VALUE=DATE:20261224", "DTEND;VALUE=DATE:20261225", summary="Heiligabend")))
        self.assertEqual((got[0]["date"], got[0]["time"], got[0]["title"]), ("2026-12-24", None, "Heiligabend"))

    def test_weekly_series_expands(self):
        got = self.parse(ics(event("s", "DTSTART;TZID=Europe/Berlin:20261103T160000", "RRULE:FREQ=WEEKLY;COUNT=8", summary="Training")))
        self.assertEqual([g["date"] for g in got], ["2026-12-01", "2026-12-08", "2026-12-15", "2026-12-22"])
        self.assertEqual(len({g["key"] for g in got}), 4)
        self.assertTrue(all(g["recurring"] and g["uid"] == "s" and g["time"] == "16:00" for g in got))

    def test_outside_and_cancelled_dropped(self):
        got = self.parse(ics(event("x", "DTSTART:20270115T100000Z"), event("y", "DTSTART:20261210T100000Z", "STATUS:CANCELLED"),
                             event("z", "DTSTART:20261210T100000Z", summary="")))
        self.assertEqual([(g["uid"], g["title"]) for g in got], [("z", "(ohne Titel)")])

    def test_broken_text(self):
        with self.assertRaises(calendars.CalendarError):
            calendars.parse_ics("kein Kalender", *WINDOW, tz=BERLIN)


class Make(unittest.TestCase):
    def test_round_trip_with_alarm(self):
        text = calendars.make_ics("orbit-1", "Zahnarzt", "2026-12-07", "15:00", "Praxis", 15, "07:30", tz=BERLIN)
        self.assertIn("TRIGGER:-PT15M", text)
        self.assertIn("BEGIN:VALARM", text)
        self.assertIn("DTEND:", text)
        got = calendars.parse_ics(text, *WINDOW, tz=BERLIN)
        self.assertEqual(got, [{"key": "orbit-1", "uid": "orbit-1", "title": "Zahnarzt", "date": "2026-12-07", "time": "15:00",
                                "place": "Praxis", "recurring": False}])

    def test_all_day_alarm_at_morning(self):
        text = calendars.make_ics("orbit-2", "Abgabe", "2026-12-09", None, "", 15, "07:30", tz=BERLIN)
        self.assertIn("DTSTART;VALUE=DATE:20261209", text)
        self.assertIn("TRIGGER:PT7H30M", text)
        self.assertEqual(calendars.parse_ics(text, *WINDOW, tz=BERLIN)[0]["time"], None)

    def test_move_keeps_the_length(self):
        text = ics(event("m", "DTSTART;TZID=Europe/Berlin:20261207T150000", "DTEND;TZID=Europe/Berlin:20261207T163000", "SEQUENCE:2"))
        moved = calendars.moved_ics(text, "2026-12-08", "09:00", tz=BERLIN)
        got = calendars.parse_ics(moved, *WINDOW, tz=BERLIN)
        self.assertEqual((got[0]["date"], got[0]["time"]), ("2026-12-08", "09:00"))
        self.assertIn("SEQUENCE:3", moved)
        self.assertIn("DTEND:20261208T093000Z", moved, "90 minutes as before, written in UTC")

    def test_edit_title_and_place(self):
        text = calendars.make_ics("e", "Zahnarzt", "2026-12-07", "15:00", "Praxis", 15, "07:30", tz=BERLIN)
        got = calendars.parse_ics(calendars.moved_ics(text, "2026-12-07", "15:00", tz=BERLIN, title="Zahnarzt Kontrolle", place=""),
                                  *WINDOW, tz=BERLIN)[0]
        self.assertEqual((got["title"], got["place"], got["time"]), ("Zahnarzt Kontrolle", "", "15:00"))
        self.assertIn("BEGIN:VALARM", calendars.moved_ics(text, "2026-12-08", None, tz=BERLIN), "the alarm stays")


if __name__ == "__main__":
    unittest.main()
