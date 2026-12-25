"""Runs against a real llama-server and a small model; skipped unless both are given.

ORBIT_LLAMA_SERVER=/path/llama-server ORBIT_LLAMA_MODEL=/path/model.gguf pytest tests/test_engine_live.py
"""
from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "payload" / "Anwendung"))
from backend import engine, llama_server as ls  # noqa: E402

PROGRAM, MODEL = os.environ.get("ORBIT_LLAMA_SERVER"), os.environ.get("ORBIT_LLAMA_MODEL")
pytestmark = pytest.mark.skipif(not (PROGRAM and MODEL), reason="needs a real llama-server and a model")
TOOL = {"type": "function", "function": {"name": "task_add", "description": "Save a task",
        "parameters": {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]}}}


@pytest.fixture
def server(tmp_path):
    server = ls.Server(Path(PROGRAM), tmp_path / "llama.log", context=2048)
    yield server
    server.stop_now()


def test_answer_tool_call_overlong_question_and_stop(server):
    async def ask(text, **options):
        return [e async for e in engine.stream(server.connection(), [{"role": "user", "content": text}], model="m", context=2048,
                                               temperature=0, **{"max_tokens": 24, **options})]

    async def go():
        await server.start(MODEL, ls.Setup("t", ("--batch-size", "128", "--ubatch-size", "128")))
        events = await ask("word " * 500 + "Say hi.")
        reading = [e for e in events if e["type"] == "reading"]
        assert len(reading) > 3 and reading[-1]["done"] == reading[-1]["total"] > 500
        stats = events[-1]["stats"]
        assert stats["write_per_s"] > 0 and not stats["estimated"]

        events = await ask("Add a task: buy milk", tools=[TOOL], max_tokens=120)
        assert [e["name"] for e in events if e["type"] == "tool"] == ["task_add"]

        with pytest.raises(engine.EngineError) as caught:
            await ask("word " * 4000)
        assert caught.value.code == "too_long"

        # Walking away while it still reads frees the model for the next question at once.
        slow = asyncio.create_task(ask("other " * 1500))
        await asyncio.sleep(0.5)
        slow.cancel()
        started = time.monotonic()
        assert (await ask("Say hi.", max_tokens=4))[-1]["type"] == "done"
        assert time.monotonic() - started < 8
    asyncio.run(go())


def test_speed_test(server):
    results = asyncio.run(ls.speed_test(server, MODEL, ls.setups(os.cpu_count())[:2], print))
    assert results[0].seconds and results[0].read_per_s and not server.alive()
