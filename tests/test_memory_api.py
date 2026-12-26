"""Long-term memory end to end: learning, recall, forgetting, search, restarts and backups."""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager

import pytest
from conftest import call, free_port, start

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


def chat_prompt(orbit) -> str:
    return [p for p in orbit.fake()["prompts"] if p.startswith("Du bist ORBIT")][-1]


@pytest.fixture(autouse=True)
def clean(orbit):
    orbit.fake({"reset": True, "loaded": []})
    yield
    orbit.fake({"reset": True, "loaded": []})


def test_learned_facts_survive_a_restart_and_are_used(orbit, tmp_path):
    orbit.fake({"facts": [FACT]})
    with server(orbit, tmp_path, memory_auto=True) as api:
        assert api("/api/chat", {"message": "Am 12.12. schreibe ich Mathe.", "conversation_id": "a"})[0] == 200
        wait(lambda: api("/api/memory")[1]["memories"])
    orbit.fake({"facts": []})
    with server(orbit, tmp_path) as api:
        facts = api("/api/memory")[1]["memories"]
        assert [f["text"] for f in facts] == [FACT] and facts[0]["source"] == "auto"
        assert api("/api/chat", {"message": "Wann ist meine Prüfung?", "conversation_id": "b"})[0] == 200
        assert FACT in chat_prompt(orbit)


def test_the_same_fact_twice_is_kept_once(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        api("/api/memory", {"text": FACT})
        status, body = api("/api/memory", {"text": FACT})
        assert status == 200 and body["updated"] is True
        assert len(api("/api/memory")[1]["memories"]) == 1


def test_forget_removes_the_fact_and_keeps_old_chats_from_bringing_it_back(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        status, body = api("/api/chat", {"message": "Merk dir, dass ich Espresso liebe.", "conversation_id": "a"})
        assert status == 200 and body["response"] == "Gemerkt: „ich Espresso liebe“"
        api("/api/chat", {"message": "Was trinke ich gern? Kaffee?", "conversation_id": "b"})
        assert "Espresso" in chat_prompt(orbit)
        status, body = api("/api/chat", {"message": "Vergiss, dass ich Espresso liebe!", "conversation_id": "b"})
        assert status == 200 and body["forgotten"] == ["ich Espresso liebe"]
        assert body["messages_hidden"] >= 2  # what was said in chat a, and this request itself
        assert api("/api/memory")[1]["memories"] == []
    with server(orbit, tmp_path) as api:
        assert api("/api/memory")[1]["memories"] == []
        api("/api/chat", {"message": "Was liebe ich? Espresso? Kaffee?", "conversation_id": "c"})
        assert "Espresso liebe" not in chat_prompt(orbit).split("Passende Stellen", 1)[-1]
        assert "ich Espresso liebe" not in chat_prompt(orbit)
        status, body = api("/api/chat", {"message": "Vergiss Lisa", "conversation_id": "c"})
        assert body["response"].startswith("Zu „Lisa“ hatte ich mir nichts gemerkt.")


def test_old_chats_come_back_when_they_fit(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        api("/api/chat", {"message": "Die Physik Klausur ist in Raum 204.", "conversation_id": "a"})
        wait(lambda: api("/api/memory")[1]["messages_waiting"] == 0)
        api("/api/chat", {"message": "In welchem Raum ist die Physik Prüfung?", "conversation_id": "b"})
        prompt = chat_prompt(orbit)
        assert "Passende Stellen aus früheren Chats" in prompt and "Raum 204" in prompt


def test_search_by_meaning_and_by_words_without_the_model(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        api("/api/memory", {"text": "Der Nutzer schreibt eine Klausur in Physik."})
        found = api("/api/memory/search?q=Pr%C3%BCfung")[1]
        assert found["mode"] == "meaning" and [m["text"] for m in found["memories"]] == ["Der Nutzer schreibt eine Klausur in Physik."]
        orbit.fake({"embed_missing": True})
        assert api("/api/memory/search?q=Pr%C3%BCfung")[1] == {"mode": "words", "memories": [], "messages": []}
        found = api("/api/memory/search?q=Physik")[1]
        assert found["mode"] == "words" and len(found["memories"]) == 1
        assert api("/api/chat", {"message": "Hallo", "conversation_id": "x"})[0] == 200, "chat works without the embedding model"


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
        first = api("/api/memory", {"text": "Der Nutzer hat eine Katze."})[1]["id"]
        api("/api/memory", {"text": "Der Nutzer spielt Gitarre."})
        assert api(f"/api/memory/{first}", {"text": "Der Nutzer hat zwei Katzen."}, "PUT")[0] == 200
        texts = {m["text"] for m in api("/api/memory")[1]["memories"]}
        assert texts == {"Der Nutzer hat zwei Katzen.", "Der Nutzer spielt Gitarre."}
        assert api(f"/api/memory/{first}", method="DELETE")[0] == 200
        assert api(f"/api/memory/{first}", method="DELETE")[0] == 404
        assert api("/api/memory/forget-all", {"confirm": "ja"})[0] == 400
        assert len(api("/api/memory")[1]["memories"]) == 1
        assert api("/api/memory/forget-all", {"confirm": "alles löschen"})[1]["deleted"] == 1
        assert api("/api/memory")[1]["memories"] == []


def test_turning_learning_off(orbit, tmp_path):
    orbit.fake({"facts": [FACT]})
    with server(orbit, tmp_path, memory_auto=True) as api:
        assert api("/api/settings/memory", {"auto": False})[1]["auto"] is False
        api("/api/chat", {"message": "Am 12.12. schreibe ich Mathe.", "conversation_id": "a"})
        time.sleep(1)
        assert api("/api/memory")[1]["memories"] == []
        assert not any("Langzeitgedächtnis" in p for p in orbit.fake()["prompts"])


def test_a_message_sent_while_orbit_learns_is_answered(orbit, tmp_path):
    orbit.fake({"facts": [FACT], "dev_delay": 2})
    with server(orbit, tmp_path, memory_auto=True) as api:
        assert api("/api/chat", {"message": "Erste Nachricht", "conversation_id": "a"})[0] == 200
        time.sleep(0.3)  # learning from the first message is now running
        status, body = api("/api/chat", {"message": "Zweite Nachricht", "conversation_id": "a"})
        assert status == 200, body


def test_deleting_a_chat(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        api("/api/chat", {"message": "Geheimnis", "conversation_id": "weg"})
        assert api("/api/conversations/weg", method="DELETE")[1]["deleted_messages"] == 2
        assert api("/api/history?conversation_id=weg")[1]["messages"] == []
        assert api("/api/conversations/weg", method="DELETE")[0] == 404
        assert api("/api/memory/search?q=Geheimnis")[1]["messages"] == []


def test_embedding_model_next_to_the_chat_model_is_fine(orbit, tmp_path):
    orbit.fake({"loaded": ["testmodell:latest", "bge-m3:latest"]})
    with server(orbit, tmp_path) as api:
        assert api("/api/health")[1]["problems"] == []
        assert api("/api/chat", {"message": "Hallo", "conversation_id": "x"})[0] == 200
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


def test_forgetting_in_the_same_chat_also_drops_it_from_the_recent_messages(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        api("/api/chat", {"message": "Merk dir, dass ich Espresso liebe.", "conversation_id": "main"})
        api("/api/chat", {"message": "Wie geht es dir?", "conversation_id": "main"})
        assert any("Espresso" in m for m in orbit.fake()["last_messages"])
        api("/api/chat", {"message": "Vergiss, dass ich Espresso liebe.", "conversation_id": "main"})
        api("/api/chat", {"message": "Was trinke ich gern?", "conversation_id": "main"})
        sent = orbit.fake()["last_messages"]
        assert not any("Espresso" in m for m in sent), sent
        assert "Wie geht es dir?" in sent, "the rest of the chat is still there"
        history = api("/api/history?conversation_id=main")[1]["messages"]
        assert any("Espresso" in m["content"] for m in history), "the chat itself still shows what was said"


def test_search_finds_exact_words_before_the_meaning_is_read_in(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        api("/api/chat", {"message": "When does the train to Dortmund leave?", "conversation_id": "train"})
        with sqlite3.connect(next(tmp_path.rglob("orbit.db"))) as con:
            con.execute("DELETE FROM message_vectors")
        found = api("/api/memory/search?q=Dortmund")[1]
        assert found["mode"] == "meaning" and "train" in [m["conversation_id"] for m in found["messages"]]
