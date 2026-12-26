"""Every screen of ORBIT in a real browser, with pictures, and what holds for all of them."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from test_app_e2e import ask, nav, no_overflow, open_page, ready, size  # noqa: F401
from test_memory_api import server, wait

playwright = pytest.importorskip("playwright.sync_api")

SHOTS = Path(os.environ.get("ORBIT_SCREENSHOTS", Path(__file__).resolve().parents[1] / "dist" / "screenshots"))
SCREENS = ["Brain", "Chat", "Calendar", "Tasks", "Notes", "Mail", "Web", "Memory", "PC", "Settings"]


@pytest.fixture(autouse=True)
def clean(orbit):
    orbit.fake({"reset": True, "loaded": []})
    yield
    orbit.fake({"reset": True, "loaded": [], "vram_share": 1.0})


def test_every_screen_opens(orbit, tmp_path, size):  # noqa: F811
    SHOTS.mkdir(parents=True, exist_ok=True)
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        for name in SCREENS:
            nav(page, name)
            page.wait_for_function("name => name === 'Brain' ? !location.hash || location.hash === '#/' || location.hash.startsWith('#/brain') : location.hash.startsWith('#/' + name.toLowerCase())", arg=name)
            page.wait_for_timeout(300)
            assert name == "Brain" or len(page.locator("section, form, ul, .quiet").first.inner_text()) > 5, f"{name} is not empty"
            no_overflow(page)
            page.screenshot(path=str(SHOTS / f"{name.lower()}-{'phone' if size[0] < 760 else 'pc'}.png"))
        assert not errors, errors  # also holds every address outside of ORBIT


def test_keys_and_the_address_used_before(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        for key, name in ((4, "tasks"), (0, "settings"), (8, "memory"), (8, "memory")):
            page.keyboard.press(f"Alt+{key}")
            page.wait_for_function("name => location.hash.startsWith('#/' + name)", arg=name)
        page.goto(api.url + "/next?panel=mails#/notes")
        page.wait_for_function("location.pathname === '/' && location.hash.startsWith('#/mail')")
        assert not errors, errors


def test_a_slow_model_and_the_one_for_self_development(orbit, tmp_path, size):  # noqa: F811
    orbit.fake({"loaded": ["testmodell:latest"], "vram_share": 0.5})
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        page.get_by_role("region", name="From ORBIT").get_by_text("Only 50% of testmodell:latest fits").wait_for()
        page.goto(api.url + "/#/settings/model")
        page.get_by_role("heading", name="This PC").wait_for()
        page.get_by_text("testmodell:latest, 50% on the graphics card").wait_for()
        page.goto(api.url + "/#/settings/development")
        choice = page.get_by_label("Model for this work")
        assert "grossmodell:latest" in choice.inner_text()
        choice.select_option("grossmodell:latest")
        wait(lambda: api("/api/system")[1]["advanced_model"] == "grossmodell:latest")
        no_overflow(page)
        assert not errors, errors


def test_a_question_while_the_chats_still_load(orbit, tmp_path, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        api("/api/chat", {"message": "Asked before", "conversation_id": "old"})
        page, errors = open_page(pw, api.url, size, path="/#/chat/old")
        held: list = []
        page.route("**/api/history*", lambda r: held.append(r) if not held else r.continue_())
        page.reload()
        ask(page, "Written quickly")
        page.wait_for_timeout(500)
        assert held, "the messages from before were still on their way"
        held[0].continue_()
        page.get_by_text("Antwort auf: Written quickly").wait_for()
        page.get_by_role("article").filter(has_text="Asked before").first.wait_for()
        ready(page)
        page.wait_for_timeout(500)
        assert page.get_by_text("Antwort auf: Written quickly").count() == 1
        assert not errors, errors


def test_the_chat_changes_the_other_screens(orbit, tmp_path, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        orbit.fake({"tool_calls": [["task_add", {"title": "Buy milk"}], ["note_save", {"text": "Repeat chapter 4", "title": "Maths"}]]})
        ask(page, "Remind me to buy milk")
        ready(page)
        nav(page, "Tasks")
        page.get_by_role("button", name="Change Buy milk").wait_for()
        nav(page, "Notes")
        page.locator("li button", has_text="Maths").wait_for()
        assert not errors, errors


def test_text_is_shown_as_text(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        api("/api/memory", {"text": "<b>Has a cat</b><img src=x onerror=alert(1)>"})
        page, errors = open_page(pw, api.url, path="/#/memory")
        page.get_by_text("<b>Has a cat</b>").wait_for()
        assert page.locator("b b, img").count() == 0
        assert not errors, errors
