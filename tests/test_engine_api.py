"""Choosing the program that runs the model, and the speed test."""
from __future__ import annotations

import json
import struct
import sys
import urllib.request

import pytest
from talk import say
from test_memory_api import server, wait
from test_phone_api import PHONE, ask, pair

SMALL = "testmodell:latest"


@pytest.fixture(autouse=True)
def clean(orbit):
    orbit.fake({"reset": True, "loaded": []})
    yield
    orbit.fake({"reset": True, "loaded": []})


@pytest.fixture
def data(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    return folder


def lines(api, path, body):
    req = urllib.request.Request(api.url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return [json.loads(line) for line in r]


def test_existing_installs_stay_on_ollama(orbit, data, llama):
    with server(orbit, data) as api:
        found = api("/api/engine")[1]
        assert (found["connection"], found["model"], found["think"], found["online"]) == ("ollama", SMALL, False, False)
        assert found["ollama"]["online"] and not found["llama"]["running"]


def test_the_model_gets_ready_while_somebody_types(orbit, data, llama):
    with server(orbit, data) as api:
        assert api("/api/chat/warm", {"conversation_id": "a"}) == (200, {"warming": False}), "Ollama loads its models itself"
        llama.steer(pause=0.3)
        llama.use(api)
        assert api("/api/chat/warm", {"conversation_id": "a"}) == (200, {"warming": True})
        assert api("/api/chat/warm", {"conversation_id": "a"}) == (200, {"warming": True})
        events = lines(api, "/api/chat/stream", {"message": "What is up?", "conversation_id": "a"})
        assert events[-1]["status"] == "done"
        assert not any(e["type"] == "waiting" for e in events), "it is no other task that keeps the model busy"
        warm, question = llama.asked()
        assert warm["max_tokens"] == 1
        assert (warm["messages"][0], warm["tools"]) == (question["messages"][0], question["tools"]), "what was read already is what the question begins with"
        assert api("/api/chat/warm", {"conversation_id": "a"}) == (200, {"warming": False}), "it is running already"
        assert len(llama.asked()) == 2
        assert [m["content"] for m in api("/api/history?conversation_id=a")[1]["messages"]][0] == "What is up?", "nothing of it stands in the chat"


def test_what_the_model_has_read_outlives_a_restart(orbit, data, llama):
    slots, shelf = llama.folder / "slots", data / "Zwischenspeicher" / "llama"

    def did():
        return slots.read_text().split() if slots.exists() else []

    def warm_and_ask(api):
        assert api("/api/chat/warm", {"conversation_id": "a"}) == (200, {"warming": True})
        assert say(orbit, api, "What is up?", chat="a").status == "done"

    with server(orbit, data) as api:
        llama.use(api)
        warm_and_ask(api)
        assert did() == ["save"]
    kept = list(shelf.iterdir())
    assert len(kept) == 1 and kept[0].suffix == ".bin"
    with server(orbit, data) as api:
        warm_and_ask(api)
        assert did() == ["save", "restore"], "put back, not read and saved again"
    kept[0].write_bytes(b"half a file")
    with server(orbit, data) as api:
        warm_and_ask(api)
        assert did() == ["save", "restore", "restore", "save"], "a broken file is thrown away and made again"
    llama.model.write_bytes(b"another model")
    with server(orbit, data) as api:
        warm_and_ask(api)
        assert did()[4:] == ["save"], "the state of one model is never given to another"


def test_a_question_without_warming_up_is_not_kept(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        assert say(orbit, api, "My secret", chat="a").status == "done"
    assert not list((data / "Zwischenspeicher" / "llama").iterdir())


def test_warming_up_a_model_that_is_gone_stays_quiet(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        llama.model.unlink()
        assert api("/api/chat/warm", {"conversation_id": "a"})[0] == 200
        answer = say(orbit, api, "Hello", chat="a")
        assert answer.status == "failed" and "gone" in answer.error


def test_llama_answers_after_ollama_made_room(orbit, data, llama):
    with server(orbit, data) as api:
        assert say(orbit, api, "Hello").status == "done"
        assert list(orbit.fake()["loaded"]) == [SMALL]
        found = llama.use(api)
        assert (found["model"], found["problems"]) == ("Qwen4-35B", [])
        assert "What is up?" in say(orbit, api, "What is up?").text
        assert api("/api/history")[1]["messages"][-1]["model"] == "Qwen4-35B"
        assert orbit.fake()["loaded"] == {}, "ORBIT's Ollama model left the graphics card"
        assert llama.asked()[-1]["key_ok"] and llama.asked()[-1]["chat_template_kwargs"] == {"enable_thinking": False}
        assert api("/api/engine")[1]["llama"]["running"]

        # And back: llama.cpp ends before Ollama loads its model.
        assert api("/api/engine", {"connection": "ollama"})[0] == 200
        assert say(orbit, api, "Hello").status == "done"
        assert not api("/api/engine")[1]["llama"]["running"]


def test_the_choice_survives_a_restart_and_the_model_can_be_put_away(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
    with server(orbit, data) as api:
        assert say(orbit, api, "Hello").status == "done"
        assert api("/api/engine/stop", {})[0] == 200
        assert not api("/api/engine")[1]["llama"]["running"]
        assert say(orbit, api, "Hello").status == "done", "the next question starts it again"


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
        answer = say(orbit, api, "Hello")
        assert answer.status == "failed" and "gone" in answer.error
        assert api("/api/engine", {"connection": "llama", "model": "C:/secret.gguf"})[0] == 404


def test_another_program_by_address(orbit, data, llama):
    with server(orbit, data) as api:
        assert api("/api/engine", {"url": "ftp://x"})[0] == 400
        assert api("/api/engine", {"url": "http://api.example.com"})[0] == 400, "a key must not travel unencrypted"
        assert api("/api/engine", {"url": "https://api.example.com/v1", "key": "abc", "connection": "openai", "model": "m"})[1]["online"]
        status, body = api("/api/engine", {"url": orbit.ollama + "/v1/"})
        assert status == 200 and not body["online"] and body["openai"]["has_key"] is False, "the old key stays with the old address"
        assert "abc" not in (data / "settings.json").read_text(encoding="utf-8")
        answer = say(orbit, api, "Hi there").text
        assert answer.startswith("Other program: ") and answer.endswith("Hi there")
        assert "return_progress" not in orbit.fake()["api_calls"][-1]["body"]


def test_only_the_pc_changes_the_model(orbit, data, llama):
    with server(orbit, data) as api:
        cookie = pair(api)
        for path, body in (("/api/engine", None), ("/api/engine", {"think": True}), ("/api/engine/test", {}), ("/api/engine/install", {}), ("/api/engine/stop", {})):
            assert ask(api, path, body, host=PHONE, cookie=cookie)[0] == 403


def test_the_next_question_uses_a_changed_context(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        assert api("/api/engine", {"context": 5000})[0] == 400
        assert api("/api/engine", {"context": 8192})[1]["context_choice"] == 8192
        assert say(orbit, api, "Hello").status == "done" and api("/api/engine")[1]["context_loaded"] == 8192
        api("/api/engine", {"context": 16384})
        assert say(orbit, api, "Hello").status == "done" and api("/api/engine")[1]["context_loaded"] == 16384, "the running model is loaded again"
        assert api("/api/engine", {"context": "auto"})[1]["context_choice"] == "auto"
    with server(orbit, data) as api:
        assert api("/api/engine", {"connection": "ollama", "context": 4096})[1]["context"] == 4096
        assert say(orbit, api, "Hello").status == "done"
        assert orbit.fake()["chats"][-1]["num_ctx"] == 4096


def says(model, limit):
    name = b"qwen4exp.context_length"
    model.write_bytes(b"GGUF" + struct.pack("<IQQQ", 3, 0, 1, len(name)) + name + struct.pack("<II", 4, limit))


def test_the_sizes_go_as_far_as_the_model(orbit, data, llama):
    with server(orbit, data) as api:
        says(llama.model, 1048576)
        found = llama.use(api)
        assert found["context_limit"] == 1048576 and found["context_choices"][-3:] == [262144, 524288, 1048576]
        assert api("/api/engine", {"context": 1048576})[1]["context_choice"] == 1048576
        assert say(orbit, api, "Hello").status == "done" and api("/api/engine")[1]["context_loaded"] == 1048576

        says(llama.model, 40960)
        found = api("/api/engine")[1]
        assert found["context_choices"] == [4096, 8192, 16384, 32768, 40960]
        assert (found["context_choice"], found["context"]) == (40960, 40960), "chosen for a bigger model, and never more than this one has"
        assert say(orbit, api, "Hello").status == "done" and api("/api/engine")[1]["context_loaded"] == 40960
        assert api("/api/engine", {"context": 40960})[0] == 200

        found = api("/api/engine", {"connection": "ollama"})[1]
        assert found["context_limit"] == 40960 and found["context_choices"][-1] == 40960, "Ollama tells it too"
        assert api("/api/engine/memory")[1]["needs"] == {}


def test_too_little_memory_is_said_in_plain_words(orbit, data, llama):
    with server(orbit, data) as api:
        llama.steer(no_room=True)
        llama.use(api)
        api("/api/engine", {"context": 524288})
        answer = say(orbit, api, "Hello")
        assert answer.status == "failed" and "not enough memory for this model with 524,288 tokens" in answer.error


def test_install_with_winget(orbit, data, llama, tmp_path, monkeypatch):
    state = tmp_path / "pc.json"
    state.write_text("{}")
    monkeypatch.setenv("ORBIT_PC_FAKE", str(state))
    with server(orbit, data) as api:
        assert api("/api/engine/install", {})[0] == 200
        assert json.loads(state.read_text())["calls"] == [["install", ["ggml.llamacpp"]]]


def test_a_folder_without_a_model_says_so(orbit, data, llama, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    program = tmp_path / "llama.cpp" / ("llama-server.exe" if sys.platform == "win32" else "llama-server")
    program.parent.mkdir()
    program.write_bytes(b"x")
    with server(orbit, data) as api:
        status, body = api("/api/engine", {"folder": str(empty)})
        assert status == 404 and "no model file" in body["detail"]
        assert api("/api/engine")[1]["llama"]["folders"] == []
        # The folder llama.cpp itself is in tells ORBIT which program to use.
        status, body = api("/api/engine", {"folder": str(program.parent)})
        assert status == 200 and (body["llama"]["program"], body["llama"]["folders"]) == (str(program), [])


def test_llama_ends_with_orbit(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        assert say(orbit, api, "Hello").status == "done"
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
