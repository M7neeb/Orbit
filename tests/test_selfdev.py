"""Self-development v2 end to end: workshop, start probe, idle scheduler, summary, rollback record."""
from __future__ import annotations

import json
import sqlite3
import sys
import time

import pytest

from conftest import REPO, call, free_port, start

sys.path.insert(0, str(REPO / "payload" / "Anwendung"))
from backend.workshop import Workshop  # noqa: E402

NOTE = "Anwendung/docs/NOTIZ_TEST.md"
SLOW = 8  # seconds the fake model "thinks" on a self-development request


@pytest.fixture
def selfdev(orbit):
    orbit.fake({"loaded": [], "reset": True})
    orbit.idle(None)
    yield
    orbit.idle(None)
    orbit.api("/api/settings/selfdev", {"auto_dev": False, "git_remote": None})
    orbit.api("/api/dev/stop", {})
    orbit.fake({"reset": True})


def wait(check, seconds=60, what=""):
    end = time.time() + seconds
    while time.time() < end:
        result = check()
        if result:
            return result
        time.sleep(0.3)
    raise AssertionError(f"timed out waiting for {what}")


def run_state(orbit):
    return orbit.api("/api/dev/status")[1]


def test_kept_change_is_tested_committed_and_reported(orbit, selfdev):
    orbit.fake({"dev_answer": {"done": False, "summary": "Notiz anlegen", "next_focus": "x",
                               "changes": [{"path": NOTE, "before": "", "after": "# Notiz\n"}]}})
    assert orbit.api("/api/dev/start", {"steps": 1})[0] == 200
    state = wait(lambda: (s := run_state(orbit))["run"]["status"].startswith("paused") and s, 240, "the cycle")
    cycle = state["cycles"][0]
    assert cycle["status"] == "accepted", f"{cycle['test_report']}\n{cycle['error']}"
    assert "Tests: bestanden" in cycle["test_report"] and "Startprobe: bestanden" in cycle["test_report"], cycle["test_report"]
    assert (orbit.root / NOTE).read_text(encoding="utf-8") == "# Notiz\n"
    assert (orbit.root / "Werkstatt" / "payload" / NOTE).exists()
    kept = orbit.api("/api/dev/summary")[1]["kept"]
    assert kept[-1]["summary"] == "Notiz anlegen" and len(kept[-1]["commit"]) == 40
    assert kept[-1]["files"] == [NOTE] and kept[-1]["pushed"] is False


def start_idle_run(orbit):
    orbit.fake({"dev_delay": SLOW})
    orbit.idle({"idle_s": 3600, "busy": False})
    assert orbit.api("/api/settings/selfdev", {"auto_dev": True, "idle_minutes": 1})[0] == 200
    return wait(lambda: (r := run_state(orbit))["active"] and r["run"]["started_by"] == "idle" and r["run"], 30, "the idle start")


def test_idle_pc_starts_and_returning_user_pauses(orbit, selfdev):
    run = start_idle_run(orbit)
    orbit.idle({"idle_s": 4, "busy": False})
    paused = wait(lambda: (r := run_state(orbit)["run"])["status"] == "paused_user_back" and r, 15, "the pause")
    assert paused["id"] == run["id"]
    assert run_state(orbit)["active"] is False


def test_fullscreen_game_pauses_an_idle_run(orbit, selfdev):
    start_idle_run(orbit)
    orbit.idle({"idle_s": 3600, "busy": True})
    wait(lambda: run_state(orbit)["run"]["status"] == "paused_user_back", 15, "the pause")


def test_chatting_pauses_an_idle_run_and_gets_an_answer(orbit, selfdev):
    start_idle_run(orbit)
    orbit.idle({})  # idle time unknown: the scheduler neither starts nor stops anything
    status, body = orbit.api("/api/chat", {"message": "Hallo", "conversation_id": "idle"})
    assert status == 200, body
    assert body["response"] == "Antwort auf: Hallo"
    assert run_state(orbit)["run"]["status"] == "paused_user_back"


def test_nothing_starts_while_the_pc_is_used(orbit, selfdev):
    orbit.idle({"idle_s": 30, "busy": False})
    orbit.api("/api/settings/selfdev", {"auto_dev": True, "idle_minutes": 1})
    time.sleep(3)
    assert run_state(orbit)["active"] is False
    assert run_state(orbit)["idle"]["idle_s"] == 30


def test_selfdev_settings(orbit, selfdev):
    status, body = orbit.api("/api/settings/selfdev", {"auto_dev": True, "idle_minutes": 20, "git_remote": "https://github.com/x/Orbit.git"})
    assert status == 200 and body["git"] is True
    sd = orbit.api("/api/system")[1]["selfdev"]
    assert (sd["auto_dev"], sd["idle_minutes"], sd["git_remote"]) == (True, 20, "https://github.com/x/Orbit.git")
    assert orbit.api("/api/settings/selfdev", {"git_remote": "ftp://x"})[0] == 400
    assert orbit.api("/api/settings/selfdev", {"git_remote": ""})[1]["git_remote"] is None
    assert orbit.api("/api/settings/selfdev", {"idle_minutes": 0})[0] == 422
    saved = json.loads((orbit.root / "Anwendung" / "config" / "settings.json").read_text(encoding="utf-8"))
    assert saved["auto_dev_idle_min"] == 20


def test_rollback_by_the_start_guard_is_recorded(orbit, tmp_path):
    data = tmp_path
    config = data / "settings.json"
    config.write_text(json.dumps({"ollama_url": "http://127.0.0.1:9", "default_model": None, "auto_dev": False}), encoding="utf-8")
    env = {"ORBIT_DATA_ROOT": str(data), "ORBIT_CONFIG": str(config)}

    def boot():
        port = free_port()
        proc = start(["backend.main:app", "--port", str(port)], orbit.root / "Anwendung", f"http://127.0.0.1:{port}/api/health", data / "server.log", env)
        return proc, f"http://127.0.0.1:{port}"

    proc, _ = boot()
    proc.terminate()
    proc.wait(10)
    con = sqlite3.connect(data / "Chats_und_Gedaechtnis" / "Datenbank" / "orbit.db")
    con.execute("INSERT INTO dev_runs(id,status,started_at,started_by) VALUES('r1','restarting','2026-01-01T00:00:00+00:00','idle')")
    con.execute("INSERT INTO dev_cycles(run_id,cycle_no,status,started_at,summary,commit_hash) VALUES('r1',2,'accepted',?,'Neue Erweiterung','abc')",
                (time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),))
    con.commit()
    con.close()
    (data / "Zwischenspeicher").mkdir()
    (data / "Zwischenspeicher" / "ORBIT_ROLLED_BACK.json").write_text(json.dumps({"run_id": "r1", "cycle_no": 2, "commit": "abc", "restored": ["Anwendung/backend/extensions/neu.py"]}), encoding="utf-8")
    proc, url = boot()
    try:
        summary = call(url + "/api/dev/summary")[1]
        assert [r["commit"] for r in summary["rolled_back"]] == ["abc"] and summary["kept"] == []
        assert call(url + "/api/dev/status")[1]["run"]["status"] == "paused_rolled_back"  # not resumed
        assert not (data / "Zwischenspeicher" / "ORBIT_ROLLED_BACK.json").exists()
    finally:
        proc.terminate()
        proc.wait(10)


def test_start_probe_catches_a_broken_extension(orbit, tmp_path):
    ws = Workshop(tmp_path, orbit.root / "Anwendung")
    ws.prepare()
    ok, report = ws._smoke_start()
    assert ok, report
    (ws.app / "backend" / "extensions" / "kaputt.py").write_text("raise RuntimeError('kaputt')\n", encoding="utf-8")
    ok, report = ws._smoke_start()
    assert not ok and "kaputt.py" in report
    ws.discard()
    assert not (ws.app / "backend" / "extensions" / "kaputt.py").exists()
    assert not list((ws.app / "backend" / "extensions").glob("*.defekt"))
