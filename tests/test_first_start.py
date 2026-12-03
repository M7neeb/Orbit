"""A fresh install from the setup .exe has no settings yet; ORBIT has to start anyway."""
from __future__ import annotations

import json
import os
import subprocess
import sys

from conftest import call, free_port, start, wait_for


def test_starts_without_settings_and_writes_defaults(orbit, tmp_path):
    config = tmp_path / "config" / "settings.json"
    port = free_port()
    env = {"ORBIT_DATA_ROOT": str(tmp_path), "ORBIT_CONFIG": str(config)}
    proc = start(["backend.main:app", "--port", str(port)], orbit.root / "Anwendung", f"http://127.0.0.1:{port}/api/health", tmp_path / "server.log", env)
    try:
        health = call(f"http://127.0.0.1:{port}/api/health")[1]
        assert health["default_model"] is None
        saved = json.loads(config.read_text(encoding="utf-8"))
        assert saved["default_model"] is None and saved["num_ctx"] == "auto" and saved["auto_dev"] is True
        assert saved["ollama_url"] == "http://127.0.0.1:11434"
    finally:
        proc.terminate()
        proc.wait(10)


def test_starts_the_way_the_desktop_app_starts_it(orbit, tmp_path):
    # The bundled Windows Python ignores the current folder (like -P here), so the desktop app names
    # the app folder with --app-dir and starts from anywhere.
    port = free_port()
    log = tmp_path / "server.log"
    env = {"ORBIT_DATA_ROOT": str(tmp_path), "ORBIT_CONFIG": str(tmp_path / "settings.json")}
    with log.open("w") as out:
        proc = subprocess.Popen([sys.executable, "-P", "-m", "uvicorn", "backend.main:app", "--app-dir", str(orbit.root / "Anwendung"),
                                 "--host", "127.0.0.1", "--port", str(port)], cwd=tmp_path, stdout=out, stderr=subprocess.STDOUT,
                                env={**os.environ, **env})
    try:
        wait_for(f"http://127.0.0.1:{port}/api/health", proc, log)
        assert call(f"http://127.0.0.1:{port}/api/health")[1]["app"] == "online"
    finally:
        proc.terminate()
        proc.wait(10)
