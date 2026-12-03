from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import self_development as sd  # noqa: E402


class FakeHTTPError(Exception):
    def __init__(self, status_code, text):
        super().__init__(text)
        self.status_code = status_code


def make_project(td: str):
    root = Path(td)
    app = root / "Anwendung"
    (app / "backend" / "extensions").mkdir(parents=True)
    (app / "frontend").mkdir()
    (app / "docs").mkdir()
    (app / "backend" / "main.py").write_text("MODEL_LOCK = 1\n", encoding="utf-8")
    (app / "backend" / "extensions" / "__init__.py").write_text('"""x"""\n', encoding="utf-8")
    (app / "frontend" / "index.html").write_text("<html><body>ORBIT</body></html>", encoding="utf-8")
    db = root / "test.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE dev_runs (id TEXT PRIMARY KEY, status TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT, cycles_completed INTEGER NOT NULL DEFAULT 0, summary TEXT, next_focus TEXT, stop_requested INTEGER NOT NULL DEFAULT 0, model_claimed_done INTEGER NOT NULL DEFAULT 0, last_error TEXT)")
    con.execute("CREATE TABLE dev_cycles (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, cycle_no INTEGER NOT NULL, status TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT, summary TEXT, changes_json TEXT, test_report TEXT, error TEXT, commit_hash TEXT, pushed INTEGER NOT NULL DEFAULT 0)")
    con.execute("INSERT INTO dev_runs(id,status,started_at) VALUES('r1','running','2026-01-01')")
    con.commit()
    con.close()
    return root, app, db


def status(db):
    con = sqlite3.connect(db)
    run = con.execute("SELECT status,cycles_completed,stop_requested FROM dev_runs WHERE id='r1'").fetchone()
    cycles = con.execute("SELECT status FROM dev_cycles ORDER BY id").fetchall()
    con.close()
    return run, [c[0] for c in cycles]


def run(coro):
    return asyncio.run(coro)


GOOD_EXTENSION = {
    "done": False, "summary": "Ping-Endpunkt", "next_focus": "weiter",
    "changes": [{"path": "Anwendung/backend/extensions/ping.py", "before": "",
                 "after": "from __future__ import annotations\nfrom fastapi import APIRouter\nrouter = APIRouter()\n\n@router.get('/api/ping')\nasync def ping():\n    return {'pong': True}\n"}],
}


class ControllerTests(unittest.TestCase):
    def test_good_extension_is_accepted_and_backed_up(self):
        with tempfile.TemporaryDirectory() as td:
            root, app, db = make_project(td)
            async def model(messages, json_mode=False):
                return json.dumps(GOOD_EXTENSION)
            result = run(sd.run_self_development("r1", root, app, db, model, 1))
            self.assertEqual(result["status"], "restart_required")  # .py-Datei -> Neustart noetig
            self.assertTrue((app / "backend" / "extensions" / "ping.py").exists())
            self.assertEqual(status(db)[1], ["accepted"])
            backups = list((root / "Backups_und_Versionen").rglob("ping.py"))
            self.assertEqual(len(backups), 1)

    def test_accepted_when_paths_are_written_differently(self):
        # On Windows paths often arrive as short names (RUNNER~1); simulated here with "Anwendung/..".
        with tempfile.TemporaryDirectory() as td:
            root, app, db = make_project(td)
            alias_root = root / "Anwendung" / ".."
            async def model(messages, json_mode=False):
                return json.dumps(GOOD_EXTENSION)
            result = run(sd.run_self_development("r1", alias_root, alias_root / "Anwendung", db, model, 1))
            self.assertEqual(result["status"], "restart_required", status(db))
            self.assertTrue((app / "backend" / "extensions" / "ping.py").exists())

    def test_database_connection_is_closed(self):
        with tempfile.TemporaryDirectory() as td:
            _, _, db = make_project(td)
            with sd._db(db) as con:
                con.execute("SELECT 1")
            with self.assertRaises(sqlite3.ProgrammingError):
                con.execute("SELECT 1")

    def test_model_http_error_pauses_immediately_without_burning_cycles(self):
        with tempfile.TemporaryDirectory() as td:
            root, app, db = make_project(td)
            async def model(messages, json_mode=False):
                raise FakeHTTPError(503, "Anfrage an Ollama fehlgeschlagen: ReadTimeout")
            result = run(sd.run_self_development("r1", root, app, db, model))
            self.assertEqual(result["status"], "paused_model_error")
            run_row, cycles = status(db)
            self.assertEqual(run_row[0], "paused_model_error")
            self.assertEqual(cycles, ["model_error"])

    def test_step_limit_one_stops_after_one_rejected_step(self):
        with tempfile.TemporaryDirectory() as td:
            root, app, db = make_project(td)
            async def model(messages, json_mode=False):
                return "das ist kein json"
            result = run(sd.run_self_development("r1", root, app, db, model, 1))
            self.assertEqual(result["status"], "paused_step_limit")
            self.assertEqual(status(db)[1], ["rejected"])

    def test_protected_files_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root, app, db = make_project(td)
            bad = {"done": False, "summary": "x", "next_focus": "y",
                   "changes": [{"path": "Anwendung/backend/main.py", "before": "MODEL_LOCK = 1\n", "after": "MODEL_LOCK = 2\n"}]}
            async def model(messages, json_mode=False):
                return json.dumps(bad)
            run(sd.run_self_development("r1", root, app, db, model, 1))
            self.assertEqual((app / "backend" / "main.py").read_text(encoding="utf-8"), "MODEL_LOCK = 1\n")
            self.assertEqual(status(db)[1], ["rejected"])

    def test_dangerous_extension_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root, app, db = make_project(td)
            bad = {"done": False, "summary": "x", "next_focus": "y",
                   "changes": [{"path": "Anwendung/backend/extensions/evil.py", "before": "", "after": "import os\nos.remove('x')\n"}]}
            async def model(messages, json_mode=False):
                return json.dumps(bad)
            run(sd.run_self_development("r1", root, app, db, model, 1))
            self.assertFalse((app / "backend" / "extensions" / "evil.py").exists())
            self.assertEqual(status(db)[1], ["rejected"])

    def test_stop_during_model_answer_applies_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            root, app, db = make_project(td)
            async def model(messages, json_mode=False):
                con = sqlite3.connect(db); con.execute("UPDATE dev_runs SET stop_requested=1"); con.commit(); con.close()
                return json.dumps(GOOD_EXTENSION)
            result = run(sd.run_self_development("r1", root, app, db, model))
            self.assertEqual(result["status"], "stopped")
            self.assertFalse((app / "backend" / "extensions" / "ping.py").exists())

    def test_cancellation_is_not_swallowed(self):
        with tempfile.TemporaryDirectory() as td:
            root, app, db = make_project(td)
            async def model(messages, json_mode=False):
                await asyncio.sleep(60)
                return "{}"
            async def scenario():
                task = asyncio.create_task(sd.run_self_development("r1", root, app, db, model))
                await asyncio.sleep(0.3)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            run(scenario())


if __name__ == "__main__":
    unittest.main()
