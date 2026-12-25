"""Choosing the program that runs the model, and the speed test."""
from __future__ import annotations

import json
import stat
import sys
import urllib.request
from pathlib import Path

import pytest
from test_memory_api import server, wait
from test_phone_api import PHONE, ask, pair

HERE = Path(__file__).parent
SMALL = "testmodell:latest"


@pytest.fixture(autouse=True)
def clean(orbit):
    orbit.fake({"reset": True, "loaded": []})
    yield
    orbit.fake({"reset": True, "loaded": []})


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
    script = HERE / "fake_llama.py"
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


@pytest.fixture
def data(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    return folder


def lines(api, path, body):
    req = urllib.request.Request(api.url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return [json.loads(line) for line in r]


def chat(api, text="Hello"):
    return api("/api/chat", {"message": text, "conversation_id": "main"})


def test_existing_installs_stay_on_ollama(orbit, data, llama):
    with server(orbit, data) as api:
        found = api("/api/engine")[1]
        assert (found["connection"], found["model"], found["think"], found["online"]) == ("ollama", SMALL, False, False)
        assert found["ollama"]["online"] and not found["llama"]["running"]


def test_llama_answers_after_ollama_made_room(orbit, data, llama):
    with server(orbit, data) as api:
        assert chat(api)[0] == 200
        assert list(orbit.fake()["loaded"]) == [SMALL]
        found = llama.use(api)
        assert (found["model"], found["problems"]) == ("Qwen4-35B", [])
        status, body = chat(api, "What is up?")
        assert status == 200 and "What is up?" in body["response"] and body["model"] == "Qwen4-35B"
        assert orbit.fake()["loaded"] == {}, "ORBIT's Ollama model left the graphics card"
        assert llama.asked()[-1]["key_ok"] and llama.asked()[-1]["chat_template_kwargs"] == {"enable_thinking": False}
        assert api("/api/engine")[1]["llama"]["running"]

        # And back: llama.cpp ends before Ollama loads its model.
        assert api("/api/engine", {"connection": "ollama"})[0] == 200
        assert chat(api)[0] == 200
        assert not api("/api/engine")[1]["llama"]["running"]


def test_the_choice_survives_a_restart_and_the_model_can_be_put_away(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
    with server(orbit, data) as api:
        assert chat(api)[0] == 200
        assert api("/api/engine/stop", {})[0] == 200
        assert not api("/api/engine")[1]["llama"]["running"]
        assert chat(api)[0] == 200, "the next question starts it again"


def test_speed_test_keeps_the_fastest_and_compares_with_ollama(orbit, data, llama):
    with server(orbit, data) as api:
        assert api("/api/engine/test", {})[0] == 400
        llama.use(api)
        got = lines(api, "/api/engine/test", {"ollama_model": SMALL})
        assert got[0] == {"type": "start", "count": 5}
        results = {r["setup"]: r for r in got if r["type"] == "result"}
        assert results["big-batches"]["write_per_s"] == 40.0 and results["big-batches"]["seconds"] == 10.0
        assert "invalid argument" in results["expert-cache"]["error"]
        assert "ollama" in results
        assert got[-1]["type"] == "done" and got[-1]["best"]["setup"] == "big-batches"
        saved = api("/api/engine")[1]
        assert saved["llama"]["tests"][str(llama.model)]["setup"] == "big-batches" and not saved["testing"]


def test_a_missing_model_file_is_explained(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        llama.model.unlink()
        assert [p["code"] for p in api("/api/health")[1]["problems"]] == ["model_missing"]
        status, body = chat(api)
        assert status == 502 and "gone" in body["detail"]
        assert api("/api/engine", {"connection": "llama", "model": "C:/secret.gguf"})[0] == 404


def test_another_program_by_address(orbit, data, llama):
    with server(orbit, data) as api:
        assert api("/api/engine", {"url": "ftp://x"})[0] == 400
        assert api("/api/engine", {"url": "http://api.example.com"})[0] == 400, "a key must not travel unencrypted"
        assert api("/api/engine", {"url": "https://api.example.com/v1", "key": "abc", "connection": "openai", "model": "m"})[1]["online"]
        status, body = api("/api/engine", {"url": orbit.ollama + "/v1/"})
        assert status == 200 and not body["online"] and body["openai"]["has_key"] is False, "the old key stays with the old address"
        assert "abc" not in (data / "settings.json").read_text(encoding="utf-8")
        assert chat(api, "Hi there")[1]["response"] == "Other program: Hi there"
        assert "return_progress" not in orbit.fake()["api_calls"][-1]["body"]


def test_only_the_pc_changes_the_model(orbit, data, llama):
    with server(orbit, data) as api:
        cookie = pair(api)
        for path, body in (("/api/engine", None), ("/api/engine", {"think": True}), ("/api/engine/test", {}), ("/api/engine/install", {}), ("/api/engine/stop", {})):
            assert ask(api, path, body, host=PHONE, cookie=cookie)[0] == 403


def test_install_with_winget(orbit, data, llama, tmp_path, monkeypatch):
    state = tmp_path / "pc.json"
    state.write_text("{}")
    monkeypatch.setenv("ORBIT_PC_FAKE", str(state))
    with server(orbit, data) as api:
        assert api("/api/engine/install", {})[0] == 200
        assert json.loads(state.read_text())["calls"] == [["install", ["ggml.llamacpp"]]]


def test_llama_ends_with_orbit(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        assert chat(api)[0] == 200
        port = llama_port(data)
    if sys.platform != "win32":  # Windows ends ORBIT without a goodbye here; the job object test covers it.
        wait(lambda: not answers(port), 10)


def llama_port(data) -> int:
    # The fake writes nothing itself; ORBIT's only listening child is found through its command line.
    import subprocess
    if sys.platform == "win32":
        return 0
    out = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout
    line = next(x for x in out.splitlines() if "fake_llama.py" in x and str(data.parent) in x)
    return int(line.split("--port ")[1].split()[0])


def answers(port: int) -> bool:
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1)
        return True
    except OSError:
        return False
