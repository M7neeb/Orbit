"""The brain shows what ORBIT holds: nothing invented, nothing left after deleting, quick when it is full."""
from __future__ import annotations

import sqlite3
import time
from datetime import date

import pytest
from talk import say
from test_memory_api import server


@pytest.fixture(autouse=True)
def clean(orbit):
    orbit.fake({"reset": True, "loaded": []})
    yield
    orbit.fake({"reset": True, "loaded": []})


def database(data):
    return sqlite3.connect(data / "Chats_und_Gedaechtnis" / "Datenbank" / "orbit.db")


def counts(body):
    return {g["id"]: g["count"] for g in body["groups"]}


def test_a_new_orbit_is_empty(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        body = api("/api/brain")[1]
        assert body["nodes"] == [] and body["links"] == [] and body["totals"] == {"notes": 0, "links": 0, "parts": 0}
        assert body["days"] == [[date.today().isoformat(), 0, 0, 0]]


def test_it_grows_and_shrinks_with_the_content(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        project = api("/api/plan/projects", {"name": "ReelVault"})[1]["id"]
        note = api("/api/plan/notes", {"title": "Release", "body": "Test on the phone.\n\nRaise the version.", "project_id": project})[1]["id"]
        assert api("/api/plan/tasks", {"title": "Fix the player", "project_id": project})[0] == 200
        assert api("/api/plan/events", {"title": "Dentist", "date": "2027-01-05"})[0] == 200
        assert say(orbit, api, "Hello there", chat="a").status == "done"
        body = api("/api/brain")[1]
        assert counts(body) == {"chats": 1, "facts": 0, "notes": 1, "plans": 2, "projects": 1}
        assert body["totals"] == {"notes": 5, "links": 2, "parts": 4}, "two paragraphs and two chat messages"
        ids = {n["id"] for n in body["nodes"]}
        assert sorted(map(tuple, body["links"])) == [(f"notes:{note}", f"projects:{project}"), ("plans:t1", f"projects:{project}")]
        assert all(a in ids and b in ids for a, b in body["links"])
        assert {n["born"] for n in body["nodes"]} == {date.today().isoformat()}

        assert api(f"/api/plan/notes/{note}", method="DELETE")[0] == 200
        assert api("/api/conversations/a", method="DELETE")[0] == 200
        body = api("/api/brain")[1]
        assert body["totals"] == {"notes": 3, "links": 1, "parts": 0}
        assert body["days"][-1][1:] == [3, 1, 0]


def test_a_fact_hangs_on_its_chat_and_the_past_is_kept(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        assert say(orbit, api, "Remember that I like tea.", ("remember", {"fact": "The user likes tea."}), chat="tea").status == "done"
        with database(tmp_path) as con:
            con.execute("INSERT INTO brain_days VALUES('2026-01-01', 9, 4, 30)")
            con.execute("UPDATE conversations SET created_at='2026-02-03T23:30:00+00:00'")
            con.execute("UPDATE messages SET created_at='broken' WHERE role='user'")
        body = api("/api/brain")[1]
        assert [list(p)[1] for p in body["links"]] == ["chats:tea"]
        assert body["days"][0] == ["2026-01-01", 9, 4, 30]
        assert body["nodes"][0]["born"] in ("2026-02-03", "2026-02-04"), "the local day"
        assert sum(n for _, n in body["nodes"][0]["parts"]) == 2


def test_a_full_brain_stays_quick_and_counts_everything(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        with database(tmp_path) as con:
            con.executemany("INSERT INTO conversations(id,title,created_at,updated_at) VALUES(?,?,?,?)", [(f"c{n}", f"Chat {n}", f"2026-{n % 12 + 1:02d}-01T10:00:00+00:00", "2026-12-01") for n in range(25_000)])
            con.executemany("INSERT INTO messages(conversation_id,role,content,created_at) VALUES(?,'user','x',?)",
                            [(f"c{n % 25_000}", f"2026-{n % 12 + 1:02d}-02T{n % 24:02d}:00:00+00:00") for n in range(100_000)])
        started = time.monotonic()
        body = api("/api/brain")[1]
        assert time.monotonic() - started < 4  # twice what the PC needs, for a busy test machine
        assert body["totals"] == {"notes": 25_000, "links": 0, "parts": 100_000}
        assert len(body["nodes"]) == 20_000 and counts(body)["chats"] == 25_000


def test_a_note_without_a_title_is_called_by_its_words(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        for body in ("\n## To **pack**\n- [ ] Charger", "- [x] Charger", "3. Museum", "#tag", "-5 degrees"):
            assert api("/api/plan/notes", {"body": body})[0] == 200
        assert {n["title"] for n in api("/api/brain")[1]["nodes"]} == {"To pack", "Charger", "Museum", "#tag", "-5 degrees"}
