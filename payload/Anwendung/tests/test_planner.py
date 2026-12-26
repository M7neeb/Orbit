"""Planner: German dates, chat commands and reminder times."""
from __future__ import annotations

import datetime as dt
import sqlite3
import sys
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import planner  # noqa: E402

NOW = dt.datetime(2026, 12, 3, 15, 0)  # a Thursday afternoon


def when(text):
    day, clock, rest = planner.parse_when(text, NOW)
    return (day.isoformat() if day else None), clock, planner.clean_title(rest)


class Dates(unittest.TestCase):
    def test_relative_days(self):
        self.assertEqual(when("morgen Mathe lernen"), ("2026-12-04", None, "Mathe lernen"))
        self.assertEqual(when("übermorgen Wäsche"), ("2026-12-05", None, "Wäsche"))
        self.assertEqual(when("heute Abgabe"), ("2026-12-03", None, "Abgabe"))
        self.assertEqual(when("in 3 Tagen Zahnarzt"), ("2026-12-06", None, "Zahnarzt"))
        self.assertEqual(when("in zwei Wochen Ferien")[0], "2026-12-17")
        self.assertEqual(when("nächste Woche Bericht")[0], "2026-12-07")

    def test_weekdays_are_always_ahead(self):
        self.assertEqual(when("Freitag Referat")[0], "2026-12-04")
        self.assertEqual(when("am Montag Training")[0], "2026-12-07")
        self.assertEqual(when("Donnerstag Chor")[0], "2026-12-10", "today's weekday means next week")
        self.assertEqual(when("bis nächsten Dienstag Aufsatz"), ("2026-12-08", None, "Aufsatz"))

    def test_calendar_dates(self):
        self.assertEqual(when("am 12.12. Klausur"), ("2026-12-12", None, "Klausur"))
        self.assertEqual(when("am 3.1. Schule"), ("2027-01-03", None, "Schule"), "January next year")
        self.assertEqual(when("24.12.2027 Feier")[0], "2027-12-24")
        self.assertEqual(when("am 5. Januar Arzt")[0], "2027-01-05")
        self.assertEqual(when("am 31.2. Quatsch")[0], None)

    def test_times(self):
        self.assertEqual(when("morgen um 15 Uhr Training"), ("2026-12-04", "15:00", "Training"))
        self.assertEqual(when("Freitag 9:30 Uhr Arzt"), ("2026-12-04", "09:30", "Arzt"))
        self.assertEqual(when("um 18.45 Kino"), ("2026-12-03", "18:45", "Kino"))
        self.assertEqual(when("um 9 Bus"), ("2026-12-04", "09:00", "Bus"), "9 o'clock has passed today")
        self.assertEqual(when("morgen früh Joggen"), ("2026-12-04", "08:00", "Joggen"))
        self.assertEqual(when("Samstag abends Party"), ("2026-12-05", "19:00", "Party"))
        self.assertEqual(when("in 2 Stunden Wäsche aufhängen"), ("2026-12-03", "17:00", "Wäsche aufhängen"))
        self.assertEqual(when("in 30 Minuten Pizza")[1], "15:30")
        picked = dt.date(2026, 12, 20)
        self.assertEqual(planner.parse_when("Arzt 9 Uhr", NOW, picked)[:2], (picked, "09:00"), "a bare time goes on the picked day")
        self.assertEqual(planner.parse_when("Arzt morgen 9 Uhr", NOW, picked)[0], dt.date(2026, 12, 4))

    def test_no_date(self):
        self.assertEqual(when("Logo zeichnen"), (None, None, "Logo zeichnen"))
        self.assertEqual(when("Morgenroutine planen")[0], None, "'Morgen' inside a word is no date")


def cmd(text):
    return planner.parse_command(text, NOW)


class English(unittest.TestCase):
    def test_days(self):
        for text, day in {"Dentist tomorrow": "2026-12-04", "Dentist today": "2026-12-03", "Dentist the day after tomorrow": "2026-12-05",
                          "Dentist on Monday": "2026-12-07", "Dentist next Tuesday": "2026-12-08", "Dentist by Friday": "2026-12-04",
                          "Dentist on fri": "2026-12-04", "Dentist Thursday": "2026-12-10", "Dentist in 3 days": "2026-12-06",
                          "Dentist in two weeks": "2026-12-17", "Dentist in a week": "2026-12-10", "Dentist next week": "2026-12-07",
                          "Dentist this weekend": "2026-12-05", "Dentist by the end of the week": "2026-12-04",
                          "Dentist on 5 January": "2027-01-05", "Dentist Jan 5th": "2027-01-05", "Dentist on the 5th of January 2028": "2028-01-05",
                          "Dentist Dec 24": "2026-12-24", "Dentist 2027-02-03": "2027-02-03", "Dentist on 5/1": "2027-01-05",
                          "Dentist 24/12/2026": "2026-12-24", "Dentist until May 2": "2027-05-02", "Dentist sept 9": "2027-09-09"}.items():
            with self.subTest(text):
                self.assertEqual(when(text), (day, None, "Dentist"))

    def test_times(self):
        for text, found in {"Call mum at 5pm": ("2026-12-03", "17:00"), "Call mum tomorrow at 9": ("2026-12-04", "09:00"),
                            "Call mum 3:30 pm": ("2026-12-03", "15:30"), "Call mum 16:45": ("2026-12-03", "16:45"), "Call mum at 14:00": ("2026-12-04", "14:00"),
                            "Call mum tomorrow at noon": ("2026-12-04", "12:00"), "Call mum tomorrow at 12am": ("2026-12-04", "00:00"),
                            "Call mum tomorrow evening": ("2026-12-04", "19:00"), "Call mum on Monday morning": ("2026-12-07", "08:00"),
                            "Call mum tonight": ("2026-12-03", "19:00"), "Call mum tonight at 8": ("2026-12-03", "20:00"),
                            "Call mum tomorrow at 7 in the evening": ("2026-12-04", "19:00"), "Call mum in 20 minutes": ("2026-12-03", "15:20"),
                            "Call mum in an hour": ("2026-12-03", "16:00"), "Call mum on Friday at 10 o'clock": ("2026-12-04", "10:00"),
                            "Call mum May 5pm": ("2026-12-03", "17:00"), "Call mum tomorrow 5 am": ("2026-12-04", "05:00"), "Call mum 5 am tomorrow": ("2026-12-04", "05:00"),
                            "Call mum tomorrow at 8 at night": ("2026-12-04", "20:00"), "Call mum tomorrow at 2 at night": ("2026-12-04", "02:00")}.items():
            with self.subTest(text):
                self.assertEqual(when(text), (*found, "Call mum May" if " May " in text else "Call mum"))
        self.assertEqual(when("Meet Ali at 3 with Sara tomorrow"), ("2026-12-04", "03:00", "Meet Ali with Sara"))

    def test_words_that_only_look_like_dates(self):
        for text in ("Buy an evening dress", "Log in", "Turn the heating on", "Read 1/2 of the book", "Watch the sun", "Look at 20% off", "March for peace",
                     "Update to 3.5", "Ask May about it", "Clean the kitchen at home", "Look at 3 options", "Look at 2", "Buy shares at 15 euros",
                     "Kapitel 2 am Laptop lesen", "Video bei 01:30 schneiden", "Review chapter 3 of May report", "Teil 1 am PC bearbeiten", "Bus 5 am Bahnhof nehmen"):
            with self.subTest(text):
                self.assertEqual(when(text), (None, None, text))
        self.assertEqual(when("Log in tomorrow")[2], "Log in")

    def test_projects(self):
        self.assertEqual(planner.take_project("Fix search for project ReelVault tomorrow at 5pm")[0], "ReelVault")
        self.assertEqual(planner.take_project("Fix search in the project Black Souls")[0], "Black Souls")

    def test_german_evening_hours(self):
        self.assertEqual(when("morgen um 8 abends Kino"), ("2026-12-04", "20:00", "Kino"))
        self.assertEqual(when("um 12 am Montag Essen"), ("2026-12-07", "12:00", "Essen"))


class Commands(unittest.TestCase):
    def test_tasks(self):
        self.assertEqual(cmd("Neue Aufgabe: Referat fertig machen bis Freitag"),
                         {"action": "task", "title": "Referat fertig machen", "project": None, "date": "2026-12-04", "time": None})
        found = cmd("Aufgabe Logo machen für Projekt Courseify")
        self.assertEqual((found["title"], found["project"]), ("Logo machen", "Courseify"))
        found = cmd("Aufgabe: Vokabeln lernen für Projekt Englisch nächste Woche")
        self.assertEqual((found["title"], found["project"], found["date"]), ("Vokabeln lernen", "Englisch", "2026-12-07"))
        found = cmd("Aufgabe Folien für Projekt Neue Webseite Freitag 14 Uhr")
        self.assertEqual((found["project"], found["date"], found["time"]), ("Neue Webseite", "2026-12-04", "14:00"))
        self.assertEqual(planner.take_project("Logo für Projekt Courseify")[0], "Courseify")
        found = cmd("Füg Milch kaufen zu meinen Aufgaben hinzu") or cmd("Pack Milch kaufen auf die Aufgabenliste")
        self.assertEqual(found["title"], "Milch kaufen")
        self.assertEqual(cmd("todo: Fahrrad flicken morgen")["date"], "2026-12-04")

    def test_reminders(self):
        found = cmd("Erinner mich Freitag um 15 Uhr an das Referat")
        self.assertEqual((found["action"], found["title"], found["date"], found["time"]), ("remind", "Referat", "2026-12-04", "15:00"))
        self.assertFalse(found["needs_context"])
        found = cmd("Erinner mich Dienstag daran.")
        self.assertTrue(found["needs_context"])
        self.assertEqual(found["date"], "2026-12-08")
        found = cmd("bitte erinnere mich in 2 Stunden, dass die Wäsche fertig ist")
        self.assertEqual((found["title"], found["time"]), ("Wäsche fertig ist", "17:00"))

    def test_events_notes_projects(self):
        found = cmd("Termin am 12.12. um 10 Uhr Zahnarzt")
        self.assertEqual((found["action"], found["title"], found["date"], found["time"]), ("event", "Zahnarzt", "2026-12-12", "10:00"))
        self.assertEqual(cmd("Notiz: Ideen für das Logo: blau, rund")["body"], "Ideen für das Logo: blau, rund")
        self.assertEqual(cmd("Notiz für Projekt Courseify: Preise prüfen"), {"action": "note", "body": "Preise prüfen", "project": "Courseify"})
        self.assertEqual(cmd("Neues Projekt: Courseify"), {"action": "project", "name": "Courseify"})
        self.assertEqual(cmd("Leg ein Projekt Mathe an"), {"action": "project", "name": "Mathe"})

    def test_done_move_delete_list(self):
        self.assertEqual(cmd("Referat ist erledigt"), {"action": "done", "query": "Referat"})
        self.assertEqual(cmd("Hake Milch kaufen ab"), {"action": "done", "query": "Milch kaufen"})
        self.assertEqual(cmd("Verschieb den Zahnarzt auf Montag um 9 Uhr"),
                         {"action": "move", "query": "Zahnarzt", "date": "2026-12-07", "time": "09:00"})
        self.assertEqual(cmd("Lösche den Termin Zahnarzt"), {"action": "delete", "kind": "event", "query": "Zahnarzt"})
        self.assertEqual(cmd("Was steht diese Woche an?")["end"], "2026-12-06")
        self.assertEqual(cmd("Was habe ich morgen vor?")["start"], "2026-12-04")

    def test_without_umlauts(self):
        self.assertEqual(cmd("Notiz fuer Projekt Mathe: Kapitel 4"), {"action": "note", "body": "Kapitel 4", "project": "Mathe"})
        self.assertEqual(cmd("Aufgabe: Bericht naechste Woche")["date"], "2026-12-07")
        self.assertEqual(cmd("Aufgabe: Wäsche uebermorgen")["date"], "2026-12-05")
        self.assertEqual(cmd("Loesche den Termin Zahnarzt"), {"action": "delete", "kind": "event", "query": "Zahnarzt"})
        self.assertEqual(cmd("Aufgabe: Steuer und neue Reifen")["title"], "Steuer und neue Reifen", "other words stay")
        self.assertEqual(planner.spell("Fuer naechsten Montag"), "Für nächsten Montag")

    def test_ordinary_chat_is_left_alone(self):
        for text in ("Wie wird das Wetter?", "Merk dir, dass ich Kaffee mag", "Ich habe heute frei",
                     "Erzähl mir was über Projekte in der Schule", "Vergiss den Termin"):
            self.assertIsNone(cmd(text), text)

    def test_when_the_model_decides(self):
        self.assertTrue(planner.needs_model("Ich muss bis Freitag noch das Referat fertig machen"))
        self.assertTrue(planner.needs_model("Kannst du mir eine Aufgabe für morgen eintragen"))
        self.assertFalse(planner.needs_model("Wann ist mein nächster Termin?"), "questions are answered by the chat")
        self.assertFalse(planner.needs_model("Erzähl einen Witz"))

    def test_model_answer(self):
        found = planner.parse_model_answer('{"aktion": "aufgabe", "titel": "das Referat fertig machen", "datum": "2026-12-04", "uhrzeit": null, "projekt": null, "rueckfrage": null}')
        self.assertEqual((found["action"], found["title"], found["date"], found["time"]), ("task", "Referat fertig machen", "2026-12-04", None))
        self.assertIsNone(planner.parse_model_answer('{"aktion": "keine"}'))
        self.assertIsNone(planner.parse_model_answer("kein json"))
        self.assertIsNone(planner.parse_model_answer('{"aktion": "aufgabe", "datum": "morgen", "uhrzeit": "25:00"}')["date"])
        self.assertIn(planner.PLAN_MARKER, planner.model_prompt(NOW))
        self.assertIn('{"aktion"', planner.model_prompt(NOW))


class Reminders(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row
        planner.init(self.con)
        planner.init(self.con)

    def add_task(self, title, day=None, clock=None):
        self.con.execute("INSERT INTO plan_tasks(title,due_date,due_time,created_at,updated_at) VALUES(?,?,?,?,?)", (title, day, clock, "x", "x"))

    def add_event(self, title, day, clock=None, before=None):
        self.con.execute("INSERT INTO plan_events(title,date,time,remind_before,created_at,updated_at) VALUES(?,?,?,?,?,?)", (title, day, clock, before, "x", "x"))

    def test_what_is_due(self):
        self.add_task("Morgens fällig", "2026-12-03")            # 08:00 today, 7 h ago: missed
        self.add_task("Gerade fällig", "2026-12-03", "14:50")    # 10 min ago: due
        self.add_task("Später", "2026-12-03", "16:00")
        self.add_task("Ohne Datum")
        self.add_event("Kino", "2026-12-03", "15:10")             # 15 min before: due now
        self.add_event("Arzt", "2026-12-03", "18:00", before=24 * 60)  # a day before: missed
        self.add_event("Uralt", "2026-11-01", "10:00")            # dropped quietly
        found = planner.due_reminders(self.con, NOW, "08:00")
        self.assertEqual([i["title"] for i in found["due"]], ["Gerade fällig", "Kino"])
        self.assertEqual({i["title"] for i in found["missed"]}, {"Morgens fällig", "Arzt"})
        self.assertIsNotNone(self.con.execute("SELECT reminded_at FROM plan_events WHERE title='Uralt'").fetchone()[0])

    def test_shown_once_and_snooze(self):
        self.add_task("Lernen", "2026-12-03", "14:55")
        item = planner.due_reminders(self.con, NOW, "08:00")["due"][0]
        planner.mark_reminded(self.con, item["kind"], item["id"], NOW)
        self.assertEqual(planner.due_reminders(self.con, NOW, "08:00")["due"], [])
        planner.snooze(self.con, "task", item["id"], NOW + dt.timedelta(hours=1))
        self.assertEqual(planner.due_reminders(self.con, NOW, "08:00")["due"], [])
        later = planner.due_reminders(self.con, NOW + dt.timedelta(hours=1, minutes=1), "08:00")
        self.assertEqual([i["title"] for i in later["due"]], ["Lernen"])

    def test_each_channel_once(self):
        self.add_task("Lernen", "2026-12-03", "14:55")
        item = planner.due_reminders(self.con, NOW, "08:00")["due"][0]
        planner.mark_reminded(self.con, "task", item["id"], NOW)
        push = planner.due_reminders(self.con, NOW, "08:00", channel="push")["due"]
        self.assertEqual([i["title"] for i in push], ["Lernen"], "the PC toast does not use up the phone's turn")
        planner.mark_sent(self.con, "push", push, NOW)
        self.assertEqual(planner.due_reminders(self.con, NOW, "08:00", channel="push")["due"], [])
        self.assertEqual(len(planner.due_reminders(self.con, NOW, "08:00", channel="telegram")["due"]), 1)

    def test_new_time_means_new_reminder_per_channel(self):
        self.add_task("Lernen", "2026-12-03", "14:55")
        push = planner.due_reminders(self.con, NOW, "08:00", channel="push")["due"]
        planner.mark_sent(self.con, "push", push, NOW)
        planner.snooze(self.con, "task", push[0]["id"], NOW + dt.timedelta(hours=1))
        self.assertEqual(planner.due_reminders(self.con, NOW + dt.timedelta(minutes=30), "08:00", channel="push")["due"], [])
        later = planner.due_reminders(self.con, NOW + dt.timedelta(minutes=61), "08:00", channel="push")["due"]
        self.assertEqual([i["title"] for i in later], ["Lernen"])

    def test_old_reminders_are_skipped_on_other_channels(self):
        self.add_event("Uralt", "2026-11-01", "10:00")
        self.assertEqual(planner.due_reminders(self.con, NOW, "08:00", channel="push"), {"due": [], "missed": []})

    def test_done_tasks_never_remind(self):
        self.add_task("Fertig", "2026-12-03", "14:55")
        self.con.execute("UPDATE plan_tasks SET done_at='x'")
        self.assertEqual(planner.due_reminders(self.con, NOW, "08:00"), {"due": [], "missed": []})


class Words(unittest.TestCase):
    def test_best_match(self):
        rows = [{"title": "Referat Geschichte"}, {"title": "Milch kaufen"}, {"title": "Zahnarzt Termin"}]
        self.assertEqual(planner.best_match(rows, "Referat")["title"], "Referat Geschichte")
        self.assertEqual(planner.best_match(rows, "den Zahnarzt")["title"], "Zahnarzt Termin")
        self.assertIsNone(planner.best_match(rows, "Fußball"))

    def test_say_date(self):
        today = NOW.date()
        self.assertEqual(planner.say_date("2026-12-04", "15:00", today), "morgen, 15:00 Uhr")
        self.assertEqual(planner.say_date("2026-12-07", None, today), "Montag")
        self.assertEqual(planner.say_date("2027-01-05", None, today), "Di, 5.1.2027")
        self.assertEqual(planner.say_date(None, None, today), "ohne Datum")


if __name__ == "__main__":
    unittest.main()
