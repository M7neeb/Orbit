"""ORBIT's workshop: a git copy of its own code where every change is tested before it is kept.

Layout inside the workshop follows the GitHub repo (payload/Anwendung/...), so commits can be pushed
to the branch `orbit-selbst`. Everything here runs git and Python as child processes; call it from a
worker thread, never from the event loop.
"""
from __future__ import annotations

import filecmp
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

BRANCH = "orbit-selbst"
SKIP = {".venv", "config", "__pycache__", ".pytest_cache", ".ruff_cache"}
SKIP_SUFFIXES = {".pyc", ".defekt", ".orbit_tmp"}
AUTHOR = ["-c", "user.name=ORBIT", "-c", "user.email=orbit@localhost"]
TEST_TIMEOUT_S = 300
SMOKE_TIMEOUT_S = 60


class WorkshopError(RuntimeError):
    pass


def find_git() -> str | None:
    found = shutil.which("git")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            for candidate in (Path(base) / "Git" / "cmd" / "git.exe", Path(base) / "Programs" / "Git" / "cmd" / "git.exe"):
                if candidate.exists():
                    return str(candidate)
    return None


def _quiet_env() -> dict:
    env = dict(os.environ)
    # Unattended at night: fail instead of waiting for a login window nobody sees.
    env.update({"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_ASKPASS": "", "SSH_ASKPASS": ""})
    return env


def _files(base: Path) -> dict[str, Path]:
    found = {}
    for path in base.rglob("*"):
        rel = path.relative_to(base)
        if any(part in SKIP or part.startswith(".") for part in rel.parts) or path.suffix in SKIP_SUFFIXES:
            continue
        if path.is_file():
            found[rel.as_posix()] = path
    return found


def _remove_tree(path: Path) -> None:
    # Git marks its object files read-only; Windows refuses to delete those without this.
    def make_writable(func, target, _):
        os.chmod(target, 0o700)
        func(target)
    shutil.rmtree(path, onerror=make_writable)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Workshop:
    def __init__(self, data_root: Path, live_app: Path, remote: str | None = None, *, git: str | None = None,
                 python: str | None = None, smoke: bool = True):
        self.path = data_root / "Werkstatt"
        self.project = self.path / "payload"
        self.app = self.project / "Anwendung"
        self.live_app = live_app
        self.remote = remote or None
        self.git_exe = git or find_git()
        self.python = python or sys.executable
        self.smoke = smoke
        self.lock = threading.Lock()

    # git ------------------------------------------------------------------------------------------
    def git(self, *args: str, check: bool = True, timeout: int = 120) -> str:
        if not self.git_exe:
            raise WorkshopError("Git ist nicht installiert.")
        proc = subprocess.run([self.git_exe, *args], cwd=self.path, env=_quiet_env(), capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=timeout)
        if check and proc.returncode != 0:
            raise WorkshopError(f"git {args[0]} fehlgeschlagen: {(proc.stderr or proc.stdout).strip()[:800]}")
        return proc.stdout.strip()

    def head(self) -> str:
        return self.git("rev-parse", "HEAD")

    def _create(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.remote:
            subprocess.run([self.git_exe, "clone", "-c", "core.autocrlf=false", self.remote, str(self.path)],
                           env=_quiet_env(), capture_output=True, text=True, timeout=600, check=False)
        if not (self.path / ".git").exists():
            # No remote, or it could not be reached: start a local history; a remote can be added later.
            if self.path.exists():
                _remove_tree(self.path)
            self.path.mkdir(parents=True)
            self.git("init", "-q")
            self.git("config", "core.autocrlf", "false")
            self.git("checkout", "-q", "-b", BRANCH)
            return
        if self.git("ls-remote", "--heads", "origin", BRANCH, check=False):
            self.git("checkout", "-q", "-B", BRANCH, f"origin/{BRANCH}")
        else:
            self.git("checkout", "-q", "-b", BRANCH)

    def discard(self) -> None:
        if (self.path / ".git").exists() and self.git("rev-parse", "--verify", "-q", "HEAD", check=False):
            self.git("reset", "-q", "--hard", "HEAD")
        self.git("clean", "-q", "-fd")

    def prepare(self) -> str:
        """Get the workshop ready for a run and make it match the installed app."""
        with self.lock:
            if not (self.path / ".git").exists():
                self._create()
            elif self.remote:
                current = self.git("remote", "get-url", "origin", check=False)
                if current != self.remote:
                    self.git("remote", "set-url" if current else "add", "origin", self.remote)
            self.discard()
            if self.git("branch", "--show-current") != BRANCH:
                self.git("checkout", "-q", "-B", BRANCH)
            changed = self._mirror_live()
            if changed:
                self.git("add", "-A", "payload/Anwendung")
                if self.git("status", "--porcelain", check=False):
                    self.git(*AUTHOR, "commit", "-q", "-m", f"Sync with installed ORBIT ({changed} files)")
                    return f"Werkstatt an installierte Version angeglichen ({changed} Dateien)."
            return "Werkstatt ist aktuell."

    def _mirror_live(self) -> int:
        live, work = _files(self.live_app), _files(self.app) if self.app.exists() else {}
        changed = 0
        for rel, src in live.items():
            dst = self.app / rel
            if rel not in work or not filecmp.cmp(src, dst, shallow=False):
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                changed += 1
        for rel, path in work.items():
            if rel not in live:
                path.unlink()
                changed += 1
        return changed

    # checks ---------------------------------------------------------------------------------------
    def run_checks(self) -> tuple[bool, str]:
        """Run ORBIT's own tests and start the changed app once. Returns (passed, report)."""
        with self.lock:
            ok, report = self._unit_tests()
            if ok and self.smoke:
                ok, smoke = self._smoke_start()
                report += "\n" + smoke
            return ok, report

    def _unit_tests(self) -> tuple[bool, str]:
        if not (self.app / "tests").exists():
            return True, "Keine Tests vorhanden."
        try:
            proc = subprocess.run([self.python, "-m", "unittest", "discover", "-s", "tests"], cwd=self.app,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=TEST_TIMEOUT_S, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        except subprocess.TimeoutExpired:
            return False, f"Tests nach {TEST_TIMEOUT_S} s abgebrochen."
        tail = (proc.stderr or proc.stdout).strip().splitlines()[-12:]
        return proc.returncode == 0, "Tests: " + ("bestanden" if proc.returncode == 0 else "FEHLGESCHLAGEN") + "\n" + "\n".join(tail)

    def _smoke_start(self) -> tuple[bool, str]:
        port = _free_port()
        # Windows can hold the probe's database a moment after it exits; a leftover temp folder is harmless.
        with tempfile.TemporaryDirectory(prefix="orbit_probe_", ignore_cleanup_errors=True) as tmp:
            data = Path(tmp)
            config = data / "settings.json"
            # Port 9 is closed: the probe never talks to the real Ollama and never loads a model.
            config.write_text(json.dumps({"ollama_url": "http://127.0.0.1:9", "default_model": None, "auto_dev": False}), encoding="utf-8")
            env = {**os.environ, "ORBIT_DATA_ROOT": str(data), "ORBIT_CONFIG": str(config), "PYTHONDONTWRITEBYTECODE": "1"}
            log_path = data / "probe.log"
            with open(log_path, "w", encoding="utf-8") as log:
                proc = subprocess.Popen([self.python, "-m", "uvicorn", "backend.main:app", "--app-dir", str(self.app),
                                         "--host", "127.0.0.1", "--port", str(port)],
                                        cwd=self.app, env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                health = self._wait_for(f"http://127.0.0.1:{port}/api/health", proc)
                if health is None:
                    return False, "Startprobe: ORBIT startet mit der Änderung nicht.\n" + log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
                health = json.loads(health)
                if health.get("extension_errors"):
                    return False, "Startprobe: defekte Erweiterung: " + "; ".join(health["extension_errors"])[:1500]
                page = self._get(f"http://127.0.0.1:{port}/")
                if not page or "</html>" not in page.lower():
                    return False, "Startprobe: das Dashboard wird nicht ausgeliefert."
                return True, "Startprobe: bestanden (Server startet, Dashboard lädt, alle Erweiterungen geladen)."
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()

    @staticmethod
    def _get(url: str) -> str | None:
        try:
            # The probe's Ollama address is closed on purpose; Windows takes ~2 s to say so.
            with urllib.request.urlopen(url, timeout=20) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception:
            return None

    def _wait_for(self, url: str, proc: subprocess.Popen) -> str | None:
        end = time.time() + SMOKE_TIMEOUT_S
        while time.time() < end:
            if proc.poll() is not None:
                return None
            body = self._get(url)
            if body is not None:
                return body
            time.sleep(0.3)
        return None

    # keeping and publishing ---------------------------------------------------------------------
    def keep(self, message: str) -> str:
        with self.lock:
            self.git("add", "-A", "payload/Anwendung")
            self.git(*AUTHOR, "commit", "-q", "-m", message)
            return self.head()

    def revert(self, commit: str, reason: str) -> str:
        with self.lock:
            self.discard()
            try:
                self.git(*AUTHOR, "revert", "--no-edit", commit)
            except WorkshopError:
                # Later commits touch the same lines: leave it, the next sync with the app takes care of it.
                self.git("revert", "--abort", check=False)
                raise
            self.git(*AUTHOR, "commit", "-q", "--amend", "-m", f"Roll back {commit[:10]}: {reason}")
            return self.head()

    def push(self) -> tuple[bool, str]:
        if not self.remote:
            return False, "Kein GitHub-Ziel eingestellt; Änderungen bleiben lokal."
        with self.lock:
            try:
                self.git("push", "-q", "-u", "origin", BRANCH, timeout=180)
                return True, "Auf GitHub hochgeladen."
            except (WorkshopError, subprocess.TimeoutExpired) as exc:
                return False, f"Hochladen fehlgeschlagen (wird später erneut versucht): {exc}"[:600]

    def commit_url(self, commit: str) -> str | None:
        remote = (self.remote or "").removesuffix(".git")
        if remote.startswith("https://github.com/"):
            return f"{remote}/commit/{commit}"
        return None
