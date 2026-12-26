"""Self-development v2: changes are tested in the workshop, kept as git commits, or dropped."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from backend import guard, idle  # noqa: E402
from backend import self_development as sd  # noqa: E402
from backend.workshop import Workshop, find_git  # noqa: E402
from test_controller import GOOD_EXTENSION, make_project, run, status  # noqa: E402

LIVE_TEST = '''import pathlib
import unittest


class Dashboard(unittest.TestCase):
    def test_dashboard_names_orbit(self):
        html = (pathlib.Path(__file__).resolve().parents[1] / "frontend" / "index.html").read_text(encoding="utf-8")
        self.assertIn("ORBIT", html)
'''

BREAKS_TEST = {"done": False, "summary": "Titel ändern", "next_focus": "x",
               "changes": [{"path": "Anwendung/frontend/index.html", "before": "ORBIT", "after": "kaputt"}]}


def temp_dir():
    return tempfile.TemporaryDirectory(ignore_cleanup_errors=True)


def make_live(td: str):
    root, app, db = make_project(td)
    (app / "tests").mkdir()
    (app / "tests" / "test_ok.py").write_text(LIVE_TEST, encoding="utf-8")
    return root, app, db


def model_says(answer: dict):
    async def model(messages, json_mode=False):
        return json.dumps(answer)
    return model


def git(path: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=path, capture_output=True, text=True, check=True).stdout.strip()


def cycle_rows(db: Path) -> list[sqlite3.Row]:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    rows = con.execute("SELECT * FROM dev_cycles ORDER BY id").fetchall()
    con.close()
    return rows


@unittest.skipUnless(find_git(), "git is not installed")
class WorkshopTests(unittest.TestCase):
    def test_tested_change_is_committed_and_applied(self):
        with temp_dir() as td:
            root, app, db = make_live(td)
            ws = Workshop(root, app, smoke=False)
            result = run(sd.run_self_development("r1", root, app, db, model_says(GOOD_EXTENSION), 1, workshop=ws))
            self.assertEqual(result["status"], "restart_required", status(db))
            self.assertTrue((app / "backend" / "extensions" / "ping.py").exists())
            self.assertTrue((ws.app / "backend" / "extensions" / "ping.py").exists())
            head = git(ws.path, "rev-parse", "HEAD")
            self.assertEqual(cycle_rows(db)[0]["commit_hash"], head)
            self.assertEqual(result["pending"]["commit"], head)
            self.assertIn("Tests: passed", cycle_rows(db)[0]["test_report"])
            self.assertEqual(git(ws.path, "status", "--porcelain"), "")
            self.assertEqual(git(ws.path, "branch", "--show-current"), "orbit-selbst")
            self.assertTrue(git(ws.path, "log", "-1", "--format=%s").startswith("Cycle 1: Ping-Endpunkt"))
            self.assertEqual(git(ws.path, "log", "-1", "--format=%an"), "ORBIT")

    def test_change_that_fails_the_tests_is_dropped(self):
        with temp_dir() as td:
            root, app, db = make_live(td)
            ws = Workshop(root, app, smoke=False)
            result = run(sd.run_self_development("r1", root, app, db, model_says(BREAKS_TEST), 1, workshop=ws))
            self.assertEqual(result["status"], "paused_step_limit")
            self.assertIn("ORBIT", (app / "frontend" / "index.html").read_text(encoding="utf-8"))
            self.assertIn("ORBIT", (ws.app / "frontend" / "index.html").read_text(encoding="utf-8"))
            self.assertEqual(git(ws.path, "status", "--porcelain"), "")
            self.assertEqual(git(ws.path, "rev-list", "--count", "HEAD"), "1")  # only the first sync
            row = cycle_rows(db)[0]
            self.assertEqual(row["status"], "rejected")
            self.assertIn("Tests: FAILED", row["test_report"])
            self.assertIsNone(row["commit_hash"])

    def test_next_attempt_after_a_dropped_change_starts_clean(self):
        with temp_dir() as td:
            root, app, db = make_live(td)
            ws = Workshop(root, app, smoke=False)
            run(sd.run_self_development("r1", root, app, db, model_says(BREAKS_TEST), 1, workshop=ws))
            result = run(sd.run_self_development("r1", root, app, db, model_says(GOOD_EXTENSION), 1, workshop=ws))
            self.assertEqual(result["status"], "restart_required")
            self.assertEqual(status(db)[1], ["rejected", "accepted"])

    def test_workshop_follows_the_installed_app(self):
        with temp_dir() as td:
            root, app, _ = make_live(td)
            ws = Workshop(root, app, smoke=False)
            self.assertIn("brought in line", ws.prepare())
            self.assertEqual(ws.prepare(), "The workshop is up to date.")
            (app / "backend" / "main.py").write_text("MODEL_LOCK = 1\n# updated\n", encoding="utf-8")
            (app / "docs" / "neu.md").write_text("x", encoding="utf-8")
            self.assertIn("(2 files)", ws.prepare())
            self.assertEqual((ws.app / "backend" / "main.py").read_text(encoding="utf-8"), "MODEL_LOCK = 1\n# updated\n")
            (app / "docs" / "neu.md").unlink()
            ws.prepare()
            self.assertFalse((ws.app / "docs" / "neu.md").exists())

    def test_installed_settings_and_environment_stay_out(self):
        with temp_dir() as td:
            root, app, _ = make_live(td)
            (app / "config").mkdir()
            (app / "config" / "settings.json").write_text("{}", encoding="utf-8")
            (app / ".venv").mkdir()
            (app / ".venv" / "x.txt").write_text("x", encoding="utf-8")
            ws = Workshop(root, app, smoke=False)
            ws.prepare()
            self.assertFalse((ws.app / "config").exists())
            self.assertFalse((ws.app / ".venv").exists())

    def test_kept_changes_are_pushed_to_the_remote(self):
        with temp_dir() as td:
            root, app, db = make_live(td)
            remote = Path(td) / "remote.git"
            subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
            ws = Workshop(root, app, str(remote), smoke=False)
            run(sd.run_self_development("r1", root, app, db, model_says(GOOD_EXTENSION), 1, workshop=ws))
            self.assertEqual(git(remote, "rev-parse", "orbit-selbst"), git(ws.path, "rev-parse", "HEAD"))
            self.assertEqual(cycle_rows(db)[0]["pushed"], 1)

    def test_a_remote_that_cannot_be_reached_keeps_work_local(self):
        with temp_dir() as td:
            root, app, db = make_live(td)
            ws = Workshop(root, app, str(Path(td) / "gibt-es-nicht.git"), smoke=False)
            result = run(sd.run_self_development("r1", root, app, db, model_says(GOOD_EXTENSION), 1, workshop=ws))
            self.assertEqual(result["status"], "restart_required")
            self.assertEqual(cycle_rows(db)[0]["pushed"], 0)
            self.assertFalse(ws.push()[0])

    def test_revert_undoes_a_kept_change(self):
        with temp_dir() as td:
            root, app, db = make_live(td)
            ws = Workshop(root, app, smoke=False)
            result = run(sd.run_self_development("r1", root, app, db, model_says(GOOD_EXTENSION), 1, workshop=ws))
            ws.revert(result["pending"]["commit"], "did not start")
            self.assertFalse((ws.app / "backend" / "extensions" / "ping.py").exists())
            self.assertTrue(git(ws.path, "log", "-1", "--format=%s").startswith("Roll back"))


class GuardTests(unittest.TestCase):
    def setup_change(self, td: str):
        root = Path(td)
        backup = root / "backup"
        (backup / "Anwendung" / "frontend").mkdir(parents=True)
        (backup / "Anwendung" / "frontend" / "index.html").write_text("alt", encoding="utf-8")
        (backup / "Anwendung" / "backend" / "extensions").mkdir(parents=True)
        (backup / "Anwendung" / "backend" / "extensions" / "neu.py").write_text(guard.NEW_FILE, encoding="utf-8")
        (root / "Anwendung" / "frontend").mkdir(parents=True)
        (root / "Anwendung" / "frontend" / "index.html").write_text("neu", encoding="utf-8")
        (root / "Anwendung" / "backend" / "extensions").mkdir(parents=True)
        (root / "Anwendung" / "backend" / "extensions" / "neu.py").write_text("x", encoding="utf-8")
        guard.pending_path(root).parent.mkdir(parents=True)
        guard.pending_path(root).write_text(json.dumps({"run_id": "r1", "cycle_no": 2, "commit": "abc", "backup": str(backup), "starts": 0}), encoding="utf-8")
        return root

    def test_nothing_pending(self):
        with temp_dir() as td:
            self.assertEqual(guard.check(Path(td), Path(td)), "ok")

    def test_change_is_undone_after_two_failed_starts(self):
        with temp_dir() as td:
            root = self.setup_change(td)
            self.assertEqual(guard.check(root, root), "waiting")
            self.assertEqual(guard.check(root, root), "waiting")
            self.assertEqual((root / "Anwendung" / "frontend" / "index.html").read_text(encoding="utf-8"), "neu")
            self.assertEqual(guard.check(root, root), "rolled_back")
            self.assertEqual((root / "Anwendung" / "frontend" / "index.html").read_text(encoding="utf-8"), "alt")
            self.assertFalse((root / "Anwendung" / "backend" / "extensions" / "neu.py").exists())
            self.assertFalse(guard.pending_path(root).exists())
            info = json.loads(guard.rolled_back_path(root).read_text(encoding="utf-8"))
            self.assertEqual((info["run_id"], info["cycle_no"], info["commit"]), ("r1", 2, "abc"))

    def test_successful_start_keeps_the_change(self):
        with temp_dir() as td:
            root = self.setup_change(td)
            self.assertEqual(guard.check(root, root), "waiting")
            guard.pending_path(root).unlink()  # what a successful start does
            self.assertEqual(guard.check(root, root), "ok")
            self.assertEqual((root / "Anwendung" / "frontend" / "index.html").read_text(encoding="utf-8"), "neu")


class IdleTests(unittest.TestCase):
    def decide(self, **kw):
        args = {"idle_s": 3600, "busy": False, "enabled": True, "idle_minutes": 15, "idle_run_active": False, "other_run_active": False, "ready": True}
        args.update(kw)
        return idle.decide(**args)

    def test_starts_when_idle_long_enough(self):
        self.assertEqual(self.decide(), "start")
        self.assertIsNone(self.decide(idle_s=14 * 60))

    def test_never_starts_when_off_busy_or_not_ready(self):
        for kw in ({"enabled": False}, {"busy": True}, {"ready": False}, {"other_run_active": True}, {"idle_s": None}):
            self.assertIsNone(self.decide(**kw), kw)

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_real_windows_calls_work(self):
        seconds = idle._windows_idle_seconds()
        self.assertGreaterEqual(seconds, 0)
        self.assertLess(seconds, 50 * 24 * 3600)
        self.assertIsInstance(idle._windows_busy(), bool)
        print("idle seconds:", seconds, "busy:", idle._windows_busy())

    def test_stops_when_the_user_is_back(self):
        self.assertEqual(self.decide(idle_run_active=True, idle_s=5), "stop")
        self.assertEqual(self.decide(idle_run_active=True, busy=True), "stop")
        self.assertEqual(self.decide(idle_run_active=True, enabled=False), "stop")
        self.assertIsNone(self.decide(idle_run_active=True))


if __name__ == "__main__":
    unittest.main()
