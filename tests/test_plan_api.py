"""Tasks, projects, notes and appointments end to end: chat, panels, restarts and reminders."""
from __future__ import annotations

import datetime as dt

import pytest
from test_memory_api import chat_prompt, server


@pytest.fixture(autouse=True)
def clean(orbit):
    orbit.fake({"reset": True, "loaded": []})
    yield
    orbit.fake({"reset": True, "loaded": []})


def say(api, text, conversation="p"):
    status, body = api("/api/chat", {"message": text, "conversation_id": conversation})
    assert status == 200, body
    return body["response"]


def plan(api):
    return api("/api/plan")[1]


def test_chat_fills_the_planner_and_it_survives_a_restart(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        assert say(api, "Neues Projekt: Courseify") == "Projekt angelegt: Courseify"
        reply = say(api, "Neue Aufgabe: Logo machen für Projekt Courseify bis Freitag")
        assert reply.startswith("Aufgabe gespeichert: Logo machen · Projekt Courseify · fällig")
        assert "Termin eingetragen: Zahnarzt" in say(api, "Termin am 12.12. um 10 Uhr Zahnarzt")
        assert say(api, "Notiz für Projekt Mathe: Kapitel 4 wiederholen") == "Notiz gespeichert · Projekt Mathe (neu angelegt)."
        assert "Ich erinnere dich" in say(api, "Erinner mich morgen um 15 Uhr an das Referat")
        assert orbit.fake()["plan_asks"] == 0, "clear commands need no model"
    with server(orbit, tmp_path) as api:
        p = plan(api)
        assert sorted(x["name"] for x in p["projects"]) == ["Courseify", "Mathe"]
        courseify = next(x for x in p["projects"] if x["name"] == "Courseify")
        assert courseify["open_tasks"] == 1
        titles = {t["title"]: t for t in p["tasks"]}
        assert titles["Logo machen"]["project_id"] == courseify["id"] and titles["Logo machen"]["due_date"]
        tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
        assert (titles["Referat"]["due_date"], titles["Referat"]["remind_at"]) == (tomorrow, f"{tomorrow}T15:00")
        assert [(e["title"], e["time"]) for e in p["events"]] == [("Zahnarzt", "10:00")]
        assert p["notes"][0]["body"] == "Kapitel 4 wiederholen"


def test_finish_move_delete_and_list_by_chat(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        say(api, "Aufgabe: Milch kaufen heute")
        say(api, "Aufgabe: Referat Geschichte morgen")
        say(api, "Termin morgen um 9 Uhr Zahnarzt")
        listed = say(api, "Was steht in den nächsten Tagen an?")
        assert "Zahnarzt" in listed and "Milch kaufen" in listed and "Referat Geschichte" in listed
        assert say(api, "Milch kaufen ist erledigt") == "Erledigt: Milch kaufen. Noch 1 offen."
        assert "Ich finde keine offene Aufgabe" in say(api, "Fußball ist erledigt")
        assert say(api, "Verschieb den Zahnarzt auf Montag").startswith("Verschoben: Zahnarzt → ")
        event = plan(api)["events"][0]
        assert event["time"] == "09:00" and dt.date.fromisoformat(event["date"]).weekday() == 0
        assert say(api, "Lösche die Aufgabe Referat") == "Gelöscht: Aufgabe „Referat Geschichte“."
        assert [t["title"] for t in plan(api)["tasks"] if not t["done_at"]] == []


def test_loose_wording_goes_to_the_model(orbit, tmp_path):
    friday = dt.date.today() + dt.timedelta(days=3)
    orbit.fake({"plan": {"aktion": "aufgabe", "titel": "Referat fertig machen", "datum": friday.isoformat(), "uhrzeit": None, "projekt": None, "rueckfrage": None}})
    with server(orbit, tmp_path) as api:
        reply = say(api, "Ich muss bis Freitag noch das Referat fertig machen")
        assert reply.startswith("Aufgabe gespeichert: Referat fertig machen")
        assert plan(api)["tasks"][0]["due_date"] == friday.isoformat()
        # A plain question with a planner word is answered by the chat, which knows the tasks.
        asks = orbit.fake()["plan_asks"]
        assert say(api, "Wann ist mein Referat fällig?").startswith("Antwort auf:")
        assert orbit.fake()["plan_asks"] == asks
        assert "Referat fertig machen" in chat_prompt(orbit)
        assert "Heute ist" in chat_prompt(orbit)
        # Ordinary chat never asks the planner model.
        say(api, "Erzähl mir einen Witz")
        assert orbit.fake()["plan_asks"] == asks


def test_remind_me_about_that_reads_the_conversation(orbit, tmp_path):
    orbit.fake({"plan": {"aktion": "aufgabe", "titel": "Mathe-Hausaufgaben", "datum": None, "uhrzeit": None, "projekt": None, "rueckfrage": None}})
    with server(orbit, tmp_path) as api:
        say(api, "Ich habe noch Mathe-Hausaufgaben auf")
        reply = say(api, "Erinner mich Dienstag daran")
        assert reply.startswith("Ich erinnere dich Dienstag") and reply.endswith("Mathe-Hausaufgaben.")
        assert "Ich habe noch Mathe-Hausaufgaben auf" in orbit.fake()["plan_messages"]
        orbit.fake({"plan": {"aktion": "aufgabe", "titel": "", "rueckfrage": "Woran genau soll ich dich erinnern?"}})
        assert say(api, "Erinner mich morgen daran") == "Woran genau soll ich dich erinnern?"
        assert len(plan(api)["tasks"]) == 1, "nothing saved when unsure"
        assert "Wann soll ich dich" in say(api, "Erinner mich an den Müll")


def test_panels_edit_and_validate(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        project = api("/api/plan/projects", {"name": "Schule"})[1]
        assert api("/api/plan/projects", {"name": "schule"})[0] == 409
        task = api("/api/plan/tasks", {"title": "Vokabeln", "project_id": project["id"], "due_date": "2030-01-02", "due_time": "08:30"})[1]
        assert api("/api/plan/tasks", {"title": "x", "due_date": "2030-02-31"})[0] == 400
        assert api("/api/plan/tasks", {"title": "x", "due_time": "25:00"})[0] == 422
        assert api("/api/plan/tasks", {"title": "x", "project_id": 999})[0] == 404
        edited = api(f"/api/plan/tasks/{task['id']}", {"due_date": None}, "PUT")[1]
        assert (edited["due_date"], edited["due_time"], edited["title"]) == (None, None, "Vokabeln"), "no time without a date"
        done = api(f"/api/plan/tasks/{task['id']}", {"done": True}, "PUT")[1]
        assert done["done_at"]
        assert api(f"/api/plan/tasks/{task['id']}", {"done": False}, "PUT")[1]["done_at"] is None
        note = api("/api/plan/notes", {"body": "Erste Zeile\nmehr Text", "project_id": project["id"]})[1]
        assert note["title"] == "Erste Zeile"
        assert api(f"/api/plan/notes/{note['id']}", {"body": "neu"}, "PUT")[1]["body"] == "neu"
        assert api(f"/api/plan/projects/{project['id']}", {"archived": True}, "PUT")[1]["archived_at"]
        assert api(f"/api/plan/projects/{project['id']}", method="DELETE")[0] == 200
        p = plan(api)
        assert p["projects"] == [] and p["tasks"][0]["project_id"] is None and p["notes"][0]["project_id"] is None, "tasks and notes stay"
        quick = api("/api/plan/quick", {"kind": "task", "text": "Referat für Projekt Deutsch morgen um 15 Uhr"})[1]
        assert (quick["title"], quick["due_time"]) == ("Referat", "15:00")
        assert plan(api)["projects"][0]["name"] == "Deutsch"
        event = api("/api/plan/quick", {"kind": "event", "text": "Kino Samstag 20 Uhr"})[1]
        assert (event["title"], event["time"]) == ("Kino", "20:00")
        picked = api("/api/plan/quick", {"kind": "event", "text": "Arzt 9 Uhr", "default_date": "2030-03-04"})[1]
        assert (picked["date"], picked["time"]) == ("2030-03-04", "09:00"), "the day picked in the calendar"
        named = api("/api/plan/quick", {"kind": "event", "text": "Kino Samstag", "default_date": "2030-03-04"})[1]
        assert named["date"] == event["date"], "a day in the text wins"
        assert api(f"/api/plan/events/{event['id']}", {"place": "Köln", "remind_before": 60}, "PUT")[1]["place"] == "Köln"


def test_old_browser_data_is_imported_once(orbit, tmp_path):
    old = {"tasks": [{"t": "Backup prüfen", "d": True}, {"t": "E-Mails durchsehen", "d": False}],
           "events": [{"t": "Messe", "d": "2030-05-01", "h": "10:00", "p": "München"}, {"t": "Vorbei", "d": "2020-01-01", "h": "09:00", "p": ""},
                      {"t": "Kaputt", "d": "morgen", "h": "9"}]}
    with server(orbit, tmp_path) as api:
        assert api("/api/plan/import", old)[1]["added"] == {"tasks": 2, "events": 2}
        assert api("/api/plan/import", old)[1]["added"] == {"tasks": 0, "events": 0}
        p = plan(api)
        assert {t["title"]: bool(t["done_at"]) for t in p["tasks"]} == {"Backup prüfen": True, "E-Mails durchsehen": False}
        assert [e["place"] for e in p["events"]] == ["München"]


def test_reminders_fire_once_and_survive_restarts(orbit, tmp_path):
    now = dt.datetime.now()
    soon = now - dt.timedelta(minutes=1)
    with server(orbit, tmp_path) as api:
        task = api("/api/plan/tasks", {"title": "Lernen", "due_date": soon.date().isoformat(), "due_time": soon.strftime("%H:%M")})[1]
        old = now - dt.timedelta(hours=2)
        late = api("/api/plan/tasks", {"title": "Verpasst", "due_date": old.date().isoformat(), "due_time": old.strftime("%H:%M")})[1]
        start = now + dt.timedelta(minutes=10)
        event = api("/api/plan/events", {"title": "Kino", "date": start.date().isoformat(), "time": start.strftime("%H:%M")})[1]
        api("/api/plan/tasks", {"title": "Später", "due_date": (now + dt.timedelta(days=2)).date().isoformat()})
        due = api("/api/reminders/due")[1]
        assert {(i["kind"], i["title"]) for i in due["due"]} == {("task", "Lernen"), ("event", "Kino")}
        assert [i["title"] for i in due["missed"]] == ["Verpasst"]
        assert due["quiet"] is False and due["enabled"] is True
        api("/api/reminders/shown", {"items": [{"kind": "event", "id": event["id"]}, {"kind": "task", "id": late["id"]}]})
        api("/api/reminders/snooze", {"kind": "task", "id": task["id"], "minutes": 60})
        assert api("/api/reminders/due")[1] == {"due": [], "missed": [], "quiet": False, "enabled": True}
    with server(orbit, tmp_path) as api:
        assert api("/api/reminders/due")[1]["due"] == [], "not again after a restart"
        api(f"/api/plan/events/{event['id']}", {"time": (now + dt.timedelta(minutes=5)).strftime("%H:%M")}, "PUT")
        assert [i["title"] for i in api("/api/reminders/due")[1]["due"]] == ["Kino"], "a new time means a new reminder"
        api("/api/reminders/done", {"kind": "event", "id": event["id"]})
        assert api("/api/reminders/done", {"kind": "task", "id": task["id"]})[0] == 200
        assert next(t for t in plan(api)["tasks"] if t["id"] == task["id"])["done_at"], "Erledigt in the notification finishes the task"
        assert api("/api/settings/reminders", {"enabled": False, "morning": "07:30", "event_lead_min": 30})[1]["morning"] == "07:30"
        api("/api/plan/tasks", {"title": "Neu", "due_date": soon.date().isoformat(), "due_time": soon.strftime("%H:%M")})
        assert api("/api/reminders/due")[1]["enabled"] is False
    with server(orbit, tmp_path) as api:
        assert api("/api/settings/reminders")[1] == {"enabled": False, "morning": "07:30", "event_lead_min": 30}
