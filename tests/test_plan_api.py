"""Tasks, projects, notes and appointments end to end: chat, panels, restarts and reminders."""
from __future__ import annotations

import datetime as dt

import pytest
from talk import known, say
from test_memory_api import server


@pytest.fixture(autouse=True)
def clean(orbit):
    orbit.fake({"reset": True, "loaded": []})
    yield
    orbit.fake({"reset": True, "loaded": []})


def plan(api):
    return api("/api/plan")[1]


def test_chat_fills_the_planner_and_it_survives_a_restart(orbit, tmp_path):
    tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    with server(orbit, tmp_path) as api:
        said = say(orbit, api, "Plan this", ("project_add", {"name": "Courseify"}), ("task_add", {"title": "Logo", "project": "courseify", "date": tomorrow}),
                   ("task_add", {"title": "Essay", "date": tomorrow, "time": "15:00", "remind": True}), ("calendar_add", {"title": "Dentist", "date": tomorrow, "time": "10:00"}),
                   ("note_save", {"text": "Repeat chapter 4", "project": "Maths"}))
        assert [s["state"] for s in said.steps] == ["done"] * 5, said.steps
    with server(orbit, tmp_path) as api:
        p = plan(api)
        assert sorted(x["name"] for x in p["projects"]) == ["Courseify", "Maths"]
        courseify = next(x for x in p["projects"] if x["name"] == "Courseify")
        assert courseify["open_tasks"] == 1
        titles = {t["title"]: t for t in p["tasks"]}
        assert (titles["Logo"]["project_id"], titles["Logo"]["due_date"]) == (courseify["id"], tomorrow)
        assert (titles["Essay"]["due_date"], titles["Essay"]["remind_at"]) == (tomorrow, f"{tomorrow}T15:00")
        assert [(e["title"], e["time"]) for e in p["events"]] == [("Dentist", "10:00")]
        assert p["notes"][0]["body"] == "Repeat chapter 4"
        listed = say(orbit, api, "What is open?", ("task_list", {})).result
        assert "Logo" in listed and "Essay" in listed and "project Courseify" in listed
        assert "Open tasks: 2" in known(orbit)
        assert say(orbit, api, "The logo is done", ("task_change", {"task": "Logo", "done": True})).result == "Done: Logo."
        assert "Logo" not in say(orbit, api, "What is open?", ("task_list", {})).result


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
