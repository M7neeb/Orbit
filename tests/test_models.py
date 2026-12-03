"""Model handling: switching between ORBIT's own models, foreign models, context size and warnings."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "payload" / "Anwendung"))
from backend import hardware  # noqa: E402

SMALL, BIG = "testmodell:latest", "grossmodell:latest"


@pytest.fixture(autouse=True)
def clean(orbit):
    def reset():
        orbit.fake({"loaded": [], "vram_share": 1.0, "reset": True})
        assert orbit.api("/api/models/select", {"model": SMALL})[0] == 200
        assert orbit.api("/api/models/advanced", {"model": None})[0] == 200
        assert orbit.api("/api/settings/context", {"num_ctx": "auto"})[0] == 200
    reset()
    yield
    reset()


def chat(orbit, text="Hallo"):
    return orbit.api("/api/chat", {"message": text, "conversation_id": "modelltest"})


def test_switches_from_own_big_model_to_default(orbit):
    orbit.api("/api/models/advanced", {"model": BIG})
    orbit.fake({"loaded": [BIG]})
    status, body = chat(orbit)
    assert status == 200, body
    state = orbit.fake()
    assert state["unloads"] == [BIG]
    assert state["chats"][-1] == {"model": SMALL, "loaded_before": [], "num_ctx": hardware.recommended_context(hardware.detect())}
    assert list(state["loaded"]) == [SMALL]


def test_switching_twice_in_a_row(orbit):
    orbit.api("/api/models/advanced", {"model": BIG})
    orbit.fake({"loaded": [BIG]})
    assert chat(orbit)[0] == 200
    orbit.fake({"loaded": [BIG]})
    assert chat(orbit)[0] == 200
    assert orbit.fake()["unloads"] == [BIG, BIG]


def test_foreign_model_is_not_touched(orbit):
    orbit.fake({"loaded": ["fremd:latest"]})
    status, body = chat(orbit)
    assert status == 409
    assert "ollama stop fremd:latest" in body["detail"]
    state = orbit.fake()
    assert state["unloads"] == [] and state["chats"] == []


def test_choosing_a_new_default_while_the_old_one_is_loaded(orbit):
    orbit.fake({"loaded": [SMALL]})
    status, body = orbit.api("/api/models/select", {"model": BIG})
    assert status == 200, body
    assert chat(orbit)[0] == 200
    assert orbit.fake()["chats"][-1]["model"] == BIG


def test_advanced_model_rules(orbit):
    assert orbit.api("/api/models/advanced", {"model": SMALL})[0] == 400
    assert orbit.api("/api/models/advanced", {"model": "gibtsnicht:latest"})[0] == 404
    status, body = orbit.api("/api/models/advanced", {"model": BIG})
    assert status == 200 and body["advanced_model"] == BIG


def test_settings_are_saved_to_disk(orbit):
    orbit.api("/api/models/advanced", {"model": BIG})
    orbit.api("/api/settings/context", {"num_ctx": 8192})
    config = orbit.root / "Anwendung" / "config"
    saved = json.loads((config / "settings.json").read_text(encoding="utf-8"))
    assert saved["advanced_model"] == BIG and saved["num_ctx"] == 8192
    assert not list(config.glob("*.tmp"))


def test_context_size_choice_reaches_the_model(orbit):
    assert orbit.api("/api/settings/context", {"num_ctx": 8192})[1]["effective"] == 8192
    chat(orbit)
    assert orbit.fake()["chats"][-1]["num_ctx"] == 8192
    assert orbit.api("/api/settings/context", {"num_ctx": 1234})[0] == 400


def test_self_development_uses_the_advanced_model(orbit):
    orbit.api("/api/models/advanced", {"model": BIG})
    orbit.fake({"loaded": [SMALL]})
    assert orbit.api("/api/dev/start", {"steps": 1})[0] == 200
    end = time.time() + 20
    while time.time() < end and not orbit.api("/api/dev/status")[1]["run"]["status"].startswith("paused"):
        time.sleep(0.2)
    chats = orbit.fake()["chats"]
    assert chats and chats[0]["model"] == BIG and chats[0]["loaded_before"] == []
    assert orbit.fake()["unloads"] == [SMALL]


def test_health_explains_slow_and_foreign_models(orbit):
    orbit.fake({"loaded": [SMALL], "vram_share": 0.5})
    codes = {p["code"] for p in orbit.api("/api/health")[1]["problems"]}
    assert codes == {"model_on_cpu"}
    orbit.fake({"loaded": ["fremd:latest"], "vram_share": 1.0})
    codes = {p["code"] for p in orbit.api("/api/health")[1]["problems"]}
    assert codes == {"foreign_model"}
    orbit.fake({"loaded": []})
    assert orbit.api("/api/health")[1]["problems"] == []


def test_system_report(orbit):
    body = orbit.api("/api/system")[1]
    assert {m["name"] for m in body["models"]} == {SMALL, BIG}
    assert body["num_ctx"] == "auto" and body["num_ctx_effective"] == body["num_ctx_recommended"]
    assert "gpus" in body["hardware"] and "ram_gb" in body["hardware"]


@pytest.mark.parametrize("vram,ctx", [(None, 8192), (4, 4096), (8, 8192), (16, 16384), (24, 32768)])
def test_recommended_context(vram, ctx):
    info = {"gpus": [{"name": "x", "vram_gb": vram}] if vram else []}
    assert hardware.recommended_context(info) == ctx


def test_model_fits():
    info = {"gpus": [{"name": "RX 7900 XTX", "vram_gb": 24}]}
    assert hardware.model_fits(8 * 1024 ** 3, info) is True
    assert hardware.model_fits(23 * 1024 ** 3, info) is False
    assert hardware.model_fits(None, info) is None
    assert hardware.model_fits(8 * 1024 ** 3, {"gpus": []}) is None


def test_detect_never_fails():
    info = hardware.detect()
    assert set(info) >= {"os", "cpu", "ram_gb", "gpus"}
    assert info["ram_gb"] and info["ram_gb"] > 0
    assert info["cpu"]
    print("detected:", info)
