"""Long-term memory end to end: learning, recall, forgetting, search, restarts and backups."""
from __future__ import annotations

import json
import sqlite3
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import pytest
from conftest import call, free_port, start
from talk import known, say

FACT = "Der Nutzer schreibt am 12.12. eine Mathe-Klausur."


@contextmanager
def server(orbit, data, **settings):
    """A separate ORBIT with its own database, so restarts can be tested."""
    config = data / "settings.json"
    if not config.exists():
        config.write_text(json.dumps({"ollama_url": orbit.ollama, "default_model": "testmodell:latest", "auto_dev": False,
                                      "memory_auto": False, **settings}), encoding="utf-8")
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    proc = start(["backend.main:app", "--port", str(port)], orbit.root / "Anwendung", url + "/api/health", data / f"server-{port}.log",
                 {"ORBIT_DATA_ROOT": str(data), "ORBIT_CONFIG": str(config), "ORBIT_IDLE_FILE": str(data / "idle.json")})
    try:
        api = lambda path, body=None, method=None: call(url + path, body, method)  # noqa: E731
        api.url = url
        api.stop = lambda: (proc.terminate(), proc.wait(10))
        yield api
    finally:
        proc.terminate()
        proc.wait(10)


def wait(check, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        result = check()
        if result:
            return result
        time.sleep(0.2)
    raise AssertionError("timed out")


@pytest.fixture(autouse=True)
def clean(orbit):
    orbit.fake({"reset": True, "loaded": []})
    yield
    orbit.fake({"reset": True, "loaded": []})


def test_learned_facts_survive_a_restart_and_are_used(orbit, tmp_path):
    orbit.fake({"facts": [FACT]})
    with server(orbit, tmp_path, memory_auto=True, learn_after_s=0.2) as api:
        assert say(orbit, api, "Am 12.12. schreibe ich Mathe.", chat="a").status == "done"
        wait(lambda: api("/api/memory")[1]["memories"])
    orbit.fake({"facts": []})
    with server(orbit, tmp_path) as api:
        facts = api("/api/memory")[1]["memories"]
        assert [f["text"] for f in facts] == [FACT] and facts[0]["source"] == "auto"
        assert say(orbit, api, "Wann ist meine Prüfung?", chat="b").status == "done"
        assert FACT in known(orbit)


def test_the_same_fact_twice_is_kept_once(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        api("/api/memory", {"text": FACT})
        status, body = api("/api/memory", {"text": FACT})
        assert status == 200 and body["updated"] is True
        assert len(api("/api/memory")[1]["memories"]) == 1


def test_forget_removes_the_fact_and_keeps_old_chats_from_bringing_it_back(orbit, tmp_path):
    loves = "Der Nutzer liebt Espresso."
    with server(orbit, tmp_path) as api:
        assert say(orbit, api, "Merk dir, dass ich Espresso liebe.", ("remember", {"fact": loves}), chat="a").result == f"Remembered: {loves}"
        say(orbit, api, "Was trinke ich gern? Kaffee?", chat="b")
        assert loves in known(orbit)
        asked = say(orbit, api, "Vergiss, dass ich Espresso liebe!", ("forget", {"about": "Espresso"}), chat="b").ask
        assert api("/api/memory")[1]["memories"], "nothing is forgotten before the yes"
        reply = api("/api/ask", {"id": asked["id"], "yes": True})[1]["response"]
        assert reply.startswith(f"Forgotten:\n- {loves}") and "older messages about it will not come up again." in reply
        assert api("/api/memory")[1]["memories"] == []
    with server(orbit, tmp_path) as api:
        assert api("/api/memory")[1]["memories"] == []
        say(orbit, api, "Was liebe ich? Espresso? Kaffee?", chat="c")
        assert "Espresso" not in known(orbit)
        asked = say(orbit, api, "Vergiss Lisa", ("forget", {"about": "Lisa"}), chat="c").ask
        assert api("/api/ask", {"id": asked["id"], "yes": True})[1]["response"].startswith("I had nothing saved about “Lisa”.")


def test_old_chats_come_back_when_they_fit(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        say(orbit, api, "Die Physik Klausur ist in Raum 204.", chat="a")
        wait(lambda: api("/api/memory")[1]["messages_waiting"] == 0)
        say(orbit, api, "In welchem Raum ist die Physik Prüfung?", chat="b")
        assert "Parts of earlier chats that fit" in known(orbit) and "Raum 204" in known(orbit)


def test_search_by_meaning_and_by_words_without_the_model(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        api("/api/memory", {"text": "Der Nutzer schreibt eine Klausur in Physik."})
        found = api("/api/memory/search?q=Pr%C3%BCfung")[1]
        assert found["mode"] == "meaning" and [m["text"] for m in found["memories"]] == ["Der Nutzer schreibt eine Klausur in Physik."]
        orbit.fake({"embed_missing": True})
        assert api("/api/memory/search?q=Pr%C3%BCfung")[1] == {"mode": "words", "memories": [], "messages": []}
        found = api("/api/memory/search?q=Physik")[1]
        assert found["mode"] == "words" and len(found["memories"]) == 1
        assert say(orbit, api, "Hello").status == "done", "chat works without the embedding model"


def test_setting_up_meaning_search_downloads_the_model(orbit, tmp_path):
    orbit.fake({"embed_missing": True})
    with server(orbit, tmp_path) as api:
        assert api("/api/memory")[1]["meaning_search"] is False
        assert api("/api/memory/setup", {})[0] == 200
        wait(lambda: api("/api/memory")[1]["setup"] == "done")
        assert orbit.fake()["pulls"] == ["bge-m3"]
        assert api("/api/memory")[1]["meaning_search"] is True


def test_edit_delete_and_forget_everything(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        first = api("/api/memory", {"text": "The user has a cat."})[1]["id"]
        api("/api/memory", {"text": "The user plays the guitar."})
        assert api(f"/api/memory/{first}", {"text": "The user has two cats."}, "PUT")[0] == 200
        texts = {m["text"] for m in api("/api/memory")[1]["memories"]}
        assert texts == {"The user has two cats.", "The user plays the guitar."}
        assert api(f"/api/memory/{first}", method="DELETE")[0] == 200
        assert api(f"/api/memory/{first}", method="DELETE")[0] == 404
        assert api("/api/memory/forget-all", {"confirm": "yes"})[0] == 400
        assert len(api("/api/memory")[1]["memories"]) == 1
        assert api("/api/memory/forget-all", {"confirm": "forget everything"})[1]["deleted"] == 1
        assert api("/api/memory")[1]["memories"] == []


def test_turning_learning_off(orbit, tmp_path):
    orbit.fake({"facts": [FACT]})
    with server(orbit, tmp_path, memory_auto=True, learn_after_s=0.2) as api:
        assert api("/api/settings/memory", {"auto": False})[1]["auto"] is False
        say(orbit, api, "Am 12.12. schreibe ich Mathe.")
        time.sleep(1.5)
        assert api("/api/memory")[1]["memories"] == []
        assert not any("ORBIT long-term memory" in p for p in orbit.fake()["prompts"])


def test_a_message_sent_while_orbit_learns_is_answered(orbit, tmp_path):
    orbit.fake({"facts": [FACT], "dev_delay": 2})
    with server(orbit, tmp_path, memory_auto=True, learn_after_s=0.2) as api:
        assert say(orbit, api, "First message").status == "done"
        wait(lambda: any("ORBIT long-term memory" in p for p in orbit.fake()["prompts"]))
        answer = say(orbit, api, "Second message")
        assert answer.status == "done", answer


def test_deleting_a_chat(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        say(orbit, api, "Secret", chat="gone")
        assert api("/api/conversations/gone", method="DELETE")[1]["deleted_messages"] == 2
        assert api("/api/history?conversation_id=gone")[1]["messages"] == []
        assert api("/api/conversations/gone", method="DELETE")[0] == 404
        assert api("/api/memory/search?q=Secret")[1]["messages"] == []


def test_embedding_model_next_to_the_chat_model_is_fine(orbit, tmp_path):
    orbit.fake({"loaded": ["testmodell:latest", "bge-m3:latest"]})
    with server(orbit, tmp_path) as api:
        assert api("/api/health")[1]["problems"] == []
        assert say(orbit, api, "Hello").status == "done"
        assert orbit.fake()["unloads"] == []


def test_backups(orbit, tmp_path):
    data, outside = tmp_path / "data", tmp_path / "Sicherung"
    data.mkdir()
    with server(orbit, data) as api:
        api("/api/memory", {"text": FACT})
        assert api("/api/settings/backup", {"backup_dir": str(data / "Innen")})[0] == 400
        assert api("/api/settings/backup", {"backup_dir": "Sicherung"})[0] == 400
        status, body = api("/api/settings/backup", {"backup_dir": str(outside)})
        assert status == 200 and len(body["written"]) == 1
        status_body = api("/api/backup")[1]
        assert status_body["folders"][0]["files"][0]["name"].startswith("ORBIT_Sicherung_")
        assert api("/api/settings/backup", {"backup_dir": str(outside)})[1]["written"] == [], "only once a day"
        assert api("/api/backup/now", {})[0] == 200
        # The drive is gone: the error is shown and ORBIT keeps running.
        for f in outside.iterdir():
            f.unlink()
        outside.rmdir()
        outside.write_text("kein Ordner")
        assert api("/api/backup/now", {})[0] == 500
        assert api("/api/backup")[1]["folders"][0]["error"]
        assert api("/api/health")[1]["app"] == "online"


def test_an_update_copies_everything_first(orbit, tmp_path):
    copies = tmp_path / "Backups_und_Versionen" / "Before updates"
    with server(orbit, tmp_path) as api:
        api("/api/memory", {"text": FACT})
        assert api("/api/backup")[1]["before_updates"] is None and not copies.exists()
    db = next(tmp_path.rglob("orbit.db"))
    con = sqlite3.connect(db)
    con.execute("UPDATE about SET value='0.9.0'")
    # An older version did not have this column yet.
    con.execute("ALTER TABLE conversations DROP COLUMN sees")
    con.commit()
    con.close()

    # As if the disk were full: ORBIT starts, says so, and tries again next time.
    copies.parent.mkdir(exist_ok=True)
    copies.write_text("in the way", encoding="utf-8")
    with server(orbit, tmp_path) as api:
        assert "no_update_copy" in [p["code"] for p in api("/api/health")[1]["problems"]]
        assert [f["text"] for f in api("/api/memory")[1]["memories"]] == [FACT]
    con = sqlite3.connect(db)
    con.execute("ALTER TABLE conversations DROP COLUMN sees")
    con.commit()
    con.close()
    copies.unlink()

    for _ in range(2):
        with server(orbit, tmp_path) as api:
            assert "no_update_copy" not in [p["code"] for p in api("/api/health")[1]["problems"]]
            assert api("/api/backup")[1]["before_updates"] == str(copies)
            assert [f["text"] for f in api("/api/memory")[1]["memories"]] == [FACT]
        [copy] = copies.iterdir()
        assert copy.name.endswith(" 0.9.0") and (copy / "settings.json").is_file()
    con = sqlite3.connect(copy / "orbit.db")
    assert "sees" not in [r[1] for r in con.execute("PRAGMA table_info(conversations)")], "the copy is from before the change"
    assert con.execute("SELECT text FROM memories").fetchall() == [(FACT,)]
    con.close()


@pytest.mark.skipif(sys.platform != "win32", reason="a Windows way to write a folder")
def test_the_desktop_app_names_its_folder_in_its_own_way(orbit, tmp_path):
    tmp_path = tmp_path.resolve()
    with server(orbit, Path(f"\\\\?\\{tmp_path}")) as api:
        assert api("/api/health")[1]["root"] == str(tmp_path)
        assert api("/api/system")[1]["selfdev"]["workshop"].startswith(str(tmp_path))
        assert api("/api/settings/backup", {"backup_dir": str(tmp_path / "Inside")})[0] == 400, "a copy next to the original is no backup"


def test_forgetting_in_the_same_chat_also_drops_it_from_the_recent_messages(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        say(orbit, api, "Merk dir, dass ich Espresso liebe.", ("remember", {"fact": "Der Nutzer liebt Espresso."}))
        say(orbit, api, "Wie geht es dir?")
        assert any("Espresso" in m for m in orbit.fake()["last_messages"])
        asked = say(orbit, api, "Vergiss, dass ich Espresso liebe.", ("forget", {"about": "Espresso"})).ask
        assert api("/api/ask", {"id": asked["id"], "yes": True})[0] == 200
        say(orbit, api, "Was trinke ich gern?")
        sent = orbit.fake()["last_messages"]
        assert not any("Espresso" in m for m in sent), sent
        assert any("Wie geht es dir?" in m for m in sent), "the rest of the chat is still there"
        history = api("/api/history?conversation_id=main")[1]["messages"]
        assert any("Espresso" in m["content"] for m in history), "the chat itself still shows what was said"


def test_search_finds_exact_words_before_the_meaning_is_read_in(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        say(orbit, api, "When does the train to Dortmund leave?", chat="train")
        with sqlite3.connect(next(tmp_path.rglob("orbit.db"))) as con:
            con.execute("DELETE FROM message_vectors")
        found = api("/api/memory/search?q=Dortmund")[1]
        assert found["mode"] == "meaning" and "train" in [m["conversation_id"] for m in found["messages"]]
