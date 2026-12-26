"""Starts ORBIT the way a user runs it (a copied install folder, uvicorn) against the fake Ollama."""
from __future__ import annotations

import json
import os
import random
import shutil
import socket
import stat
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


# The real Tailscale of this computer is never asked or changed.
NO_TAILSCALE = {"installed": False, "running": False, "url": None, "problem": "missing", "enable_url": None}


def free_port() -> int:
    # Below the range the system hands out to every connection, so nobody takes it before the server starts.
    while True:
        port = random.SystemRandom().randrange(20000, 32000)
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port


def wait_for(url: str, proc: subprocess.Popen, log: Path, seconds: float = 30) -> None:
    end = time.time() + seconds
    while time.time() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"server exited: {log.read_text(errors='replace')}")
        try:
            # Generous: with Ollama off, Windows needs ~2 s to report a refused connection.
            urllib.request.urlopen(url, timeout=10)
            return
        except Exception:
            time.sleep(0.2)
    raise TimeoutError(url)


def start(args: list[str], cwd: Path, url: str, log: Path, env: dict | None = None) -> subprocess.Popen:
    # Log to a file, not a pipe: nobody reads the pipe, and on Windows it fills after ~4 KB and
    # then blocks the server.
    with log.open("w") as out:
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", *args], cwd=cwd,
                                stdout=out, stderr=subprocess.STDOUT, text=True, env={"ORBIT_TAILSCALE_FAKE": json.dumps(NO_TAILSCALE), **os.environ, **(env or {})})
    wait_for(url, proc, log)
    return proc


def call(url: str, data: dict | None = None, method: str | None = None) -> tuple[int, dict]:
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method or ("POST" if body is not None else "GET"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


@dataclass
class Orbit:
    url: str
    ollama: str
    root: Path

    def api(self, path: str, data: dict | None = None):
        return call(self.url + path, data)

    def fake(self, data: dict | None = None):
        return call(self.ollama + "/test/state", data)[1]

    def idle(self, state: dict | None) -> None:
        """Tell ORBIT how long nobody has touched the PC (None: unknown, as on Linux)."""
        path = self.root / "idle.json"
        if state is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(json.dumps(state), encoding="utf-8")


@pytest.fixture(scope="session")
def orbit(tmp_path_factory):
    root = tmp_path_factory.mktemp("orbit")
    shutil.copytree(REPO / "payload", root, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    o_port, a_port = free_port(), free_port()
    (root / "Anwendung" / "config").mkdir(parents=True, exist_ok=True)
    (root / "Anwendung" / "config" / "settings.json").write_text(json.dumps({
        "ollama_url": f"http://127.0.0.1:{o_port}", "default_model": "testmodell:latest", "max_loaded_models": 1,
        "auto_dev": False, "auto_dev_check_s": 1, "memory_auto": False,
    }), encoding="utf-8")
    procs = [start(["fake_ollama:app", "--port", str(o_port)], REPO / "tests", f"http://127.0.0.1:{o_port}/api/version", root / "fake_ollama.log")]
    try:
        procs.append(start(["backend.main:app", "--port", str(a_port)], root / "Anwendung", f"http://127.0.0.1:{a_port}/api/health", root / "orbit_server.log",
                           env={"ORBIT_IDLE_FILE": str(root / "idle.json")}))
        yield Orbit(f"http://127.0.0.1:{a_port}", f"http://127.0.0.1:{o_port}", root)
    finally:
        for p in procs:
            p.terminate()
            p.wait(10)
        # Keep the server logs next to the screenshots so a failed CI run can be read afterwards.
        logs = REPO / "dist" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        for name in ("fake_ollama.log", "orbit_server.log", "Protokolle/orbit.log"):
            if (root / name).exists():
                shutil.copy(root / name, logs / name.replace("/", "_"))


@pytest.fixture
def llama(tmp_path, monkeypatch):
    """A stand-in for llama-server, a folder with a model file, and a way to steer both."""
    class Llama:
        folder = tmp_path / "llama"

        def steer(self, **state):
            (self.folder / "state.json").write_text(json.dumps(state), encoding="utf-8")

        def asked(self):
            path = self.folder / "asked"
            return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

        def use(self, api):
            for change in ({"program": str(self.program)}, {"folder": str(self.folder / "models")}, {"connection": "llama", "model": str(self.model)}):
                status, body = api("/api/engine", change)
                assert status == 200, body
            return body

    it = Llama()
    it.model = it.folder / "models" / "Qwen4-35B.gguf"
    it.model.parent.mkdir(parents=True)
    it.model.write_bytes(b"x" * 1000)
    it.steer()
    script = REPO / "tests" / "fake_llama.py"
    if sys.platform == "win32":
        it.program = it.folder / "llama-server.cmd"
        it.program.write_text(f'@"{sys.executable}" "{script}" %*\n')
    else:
        it.program = it.folder / "llama-server"
        it.program.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
        it.program.chmod(it.program.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("ORBIT_FAKE_LLAMA", str(it.folder / "state.json"))
    monkeypatch.setenv("ORBIT_SECRETS_FILE", str(tmp_path / "secrets.json"))
    return it
