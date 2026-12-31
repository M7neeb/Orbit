"""Each chat can talk to a model of its own."""
from __future__ import annotations

import sqlite3

from test_app_e2e import open_page, playwright, ready, size  # noqa: F401
from test_chat_stream import ask, history, text
from test_memory_api import server
from test_pc_api import clean, data  # noqa: F401
from test_phone_api import PHONE, pair
from test_phone_api import ask as raw

SMALL, BIG = "ollama:testmodell:latest", "ollama:grossmodell:latest"


def offers(api):
    return {m["name"]: m for m in api("/api/chat/models")[1]["models"]}


def model_of(api, chat="main"):
    return history(api, chat)["messages"][-1]["stats"]["model"]


def test_a_chat_keeps_the_model_that_was_picked(orbit, data, llama):  # noqa: F811
    other = llama.model.with_name("Tiny-3B.gguf")
    other.write_bytes(b"y" * 500)
    with server(orbit, data) as api:
        llama.use(api)
        found = api("/api/chat/models")[1]
        assert {m["name"] for m in found["models"]} >= {"Qwen4-35B", "Tiny-3B", "testmodell", "grossmodell"}
        assert str(llama.folder) not in str(found) and found["usual"] == offers(api)["Qwen4-35B"]["id"], "where a file lies is nobody's business"
        ask(api, "Hello")
        assert model_of(api) == "Qwen4-35B" and history(api)["model"] is None
        # The same program with another file, then another program, in the middle of a chat.
        assert api("/api/chat/model", {"conversation_id": "main", "model": offers(api)["Tiny-3B"]["id"]})[1]["model"]["name"] == "Tiny-3B"
        ask(api, "And now?")
        assert model_of(api) == "Tiny-3B" and len(llama.asked()[-1]["messages"]) > 3, "it knows what was said before"
        before = len(llama.asked())
        api("/api/chat/model", {"conversation_id": "main", "model": BIG})
        assert text(ask(api, "Who are you?")) and model_of(api) == "grossmodell:latest" and len(llama.asked()) == before
        assert list(orbit.fake()["loaded"]) == ["grossmodell:latest"]
        # Another chat still talks to the usual one, and Ollama gives the memory back first.
        ask(api, "Hi", "two")
        assert model_of(api, "two") == "Qwen4-35B" and orbit.fake()["loaded"] == {}
        # Picked before the first message.
        ask(api, "Hi", "three", model=SMALL)
        assert model_of(api, "three") == "testmodell:latest" and history(api, "three")["model"] == {"id": SMALL, "name": "testmodell", "online": False}
        last = history(api, "three")["messages"][-1]["id"]
        api("/api/chat/model", {"conversation_id": "three", "model": BIG})
        ask(api, "", "three", retry_of=last)
        assert model_of(api, "three") == "grossmodell:latest", "try again asks the one that is chosen now"
        assert api("/api/engine")[1]["model"] == "Qwen4-35B", "the settings stay"
    with server(orbit, data) as api:
        ask(api, "Still there?")
        assert model_of(api) == "grossmodell:latest"
        api("/api/chat/model", {"conversation_id": "main", "model": None})
        ask(api, "Back?")
        assert model_of(api) == "Qwen4-35B"


def test_what_cannot_be_picked(orbit, data, llama):  # noqa: F811
    other = llama.model.with_name("Tiny-3B.gguf")
    other.write_bytes(b"y" * 500)
    with server(orbit, data) as api:
        llama.use(api)
        tiny = offers(api)["Tiny-3B"]["id"]
        ask(api, "Hi", model=tiny)
        assert api("/api/chat/model", {"conversation_id": "main", "model": "ollama:nothing"})[0] == 404
        assert api("/api/chat/model", {"conversation_id": "nope", "model": tiny})[0] == 404
        assert api("/api/chat/stream", {"message": "Hi", "model": "llama:0", "conversation_id": "x"})[0] == 404
        other.unlink()
        status, why = api("/api/chat/stream", {"message": "Hi", "conversation_id": "main"})
        assert status == 400 and "Tiny-3B" in why["detail"] and len(history(api)["messages"]) == 2, "nothing is lost or half written"
        # The internet is opened at the PC only.
        api("/api/engine", {"connection": "openai", "url": "https://models.example.com", "model": "cloud-1"})
        api("/api/engine", {"connection": "llama"})
        cloud, cookie = offers(api)["cloud-1"], pair(api)
        assert cloud["online"] is True
        assert raw(api, "/api/chat/model", {"conversation_id": "main", "model": cloud["id"]}, host=PHONE, cookie=cookie)[0] == 403
        assert raw(api, "/api/chat/stream", {"message": "Hi", "conversation_id": "y", "model": cloud["id"]}, host=PHONE, cookie=cookie)[0] == 403
        assert raw(api, "/api/chat/model/usual", {"model": BIG}, host=PHONE, cookie=cookie)[0] == 403
        assert raw(api, "/api/chat/model", {"conversation_id": "main", "model": BIG}, host=PHONE, cookie=cookie)[0] == 200
        assert api("/api/chat/model", {"conversation_id": "main", "model": cloud["id"]})[1]["model"]["online"] is True


def test_the_size_of_the_usual_model_is_not_forced_on_another(orbit, data, llama):  # noqa: F811
    with server(orbit, data, num_ctx=32768) as api:
        llama.use(api)
        ask(api, "Hi")
        ask(api, "Hi", "two", model=BIG)
        assert orbit.fake()["last_body"]["options"]["num_ctx"] == 16384
        assert api("/api/engine")[1]["context"] == 32768
        with sqlite3.connect(next(data.rglob("orbit.db"))) as con:
            assert con.execute("SELECT COUNT(*) FROM conversations WHERE model IS NOT NULL").fetchone()[0] == 1


def test_on_the_screens(orbit, data, llama, size):  # noqa: F811
    llama.model.with_name("Tiny-3B-abliterated-Q4_K_M.gguf").write_bytes(b"y" * 500)
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        llama.use(api)
        page, errors = open_page(pw, api.url, size, "/#/chat")
        page.get_by_role("button", name="Model: Qwen4-35B").click()
        group = page.get_by_role("group", name="Model of this chat")
        assert group.get_by_role("button", name="Qwen4-35B usual").get_attribute("aria-pressed") == "true"
        group.get_by_role("button", name="Tiny-3B").click()
        page.get_by_text("You are talking to Tiny-3B.").wait_for()
        page.get_by_label("Your message").fill("Hello")
        page.get_by_role("button", name="Ask", exact=True).click()
        ready(page)
        page.locator(".answer small", has_text="Tiny-3B").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.reload()
        page.get_by_role("button", name="Model: Tiny-3B").wait_for()
        page.get_by_role("button", name="New").first.click()
        page.get_by_role("button", name="Model: Qwen4-35B").wait_for()
        page.go_back()
        page.get_by_role("button", name="Model: Tiny-3B").click()
        group.get_by_role("button", name="Use Tiny-3B in all chats").click()
        group.get_by_role("button", name="Tiny-3B").get_by_text("usual").wait_for()
        group.get_by_role("button", name="Done").click()
        page.get_by_role("button", name="New").first.click()
        page.get_by_role("button", name="Model: Tiny-3B").wait_for()
        assert errors == [] and api("/api/engine")[1]["model"].startswith("Tiny-3B")
