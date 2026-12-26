"""Mail and outside calendars together with the chat and the calendar."""
from __future__ import annotations

import pytest
from mail_world import world  # noqa: F401
from test_app_e2e import ask, nav, open_page, ready
from test_calendar_api import dav, fake_events  # noqa: F401
from test_mail_api import box, connect  # noqa: F401
from test_memory_api import server, wait

playwright = pytest.importorskip("playwright.sync_api")


def test_a_draft_from_the_chat_is_changed_first(orbit, tmp_path, world):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        connect(api, world)
        wait(lambda: len(api("/api/mail")[1]["mails"]) == 2)
        page, errors = open_page(pw, api.url, path="/#/chat")
        orbit.fake({"tool_calls": [["mail_draft", {"to": "Lisa", "subject": "Later", "text": "I am nearly there."}]]})
        ask(page, "Tell Lisa I am nearly there")
        card = page.get_by_role("region", name="ORBIT asks")
        card.get_by_role("button", name="Change").click()
        assert page.get_by_label("Text", exact=True).input_value() == "I am nearly there."
        assert "lisa@example.org" in page.get_by_label("To", exact=True).input_value()
        nav(page, "Chat")
        ready(page)
        assert page.get_by_role("button", name="Send", exact=True).count() == 0, "the unchanged draft cannot go out next to the changed one"
        assert world.box.sent == [] and not errors, errors


def test_calendars_of_others(orbit, tmp_path, world):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        connect(api, world)
        api("/api/calendars/google", {"name": "School", "url": orbit.ollama + "/ics/schule"})
        api("/api/calendars/refresh", {})
        page, errors = open_page(pw, api.url, path="/#/calendar")
        wait(lambda: {"Zahnarzt", "Familienessen", "Mathe-Klausur"} <= {e["title"] for e in api("/api/plan")[1]["events"]})
        day = next(e["date"] for e in api("/api/plan")[1]["events"] if e["title"] == "Zahnarzt")
        page.goto(f"{api.url}/#/calendar/{day}")
        page.reload()
        mine = page.get_by_role("button", name="Change Zahnarzt")
        mine.wait_for()
        for title in ("Familienessen", "Mathe-Klausur"):
            page.locator("li", has_text=title).first.wait_for()
            assert page.get_by_role("button", name=f"Change {title}").count() == 0, "ORBIT only changes what it may"
        mine.click()
        page.get_by_role("button", name="Delete Zahnarzt").click()
        page.get_by_role("button", name="Keep").click()
        assert len(fake_events(orbit)) == 1
        box = page.get_by_label("New appointment", exact=True)
        box.fill("Cinema at 20:00")
        box.press("Enter")
        page.get_by_role("button", name="Change Cinema").wait_for()
        wait(lambda: len(fake_events(orbit)) == 2)
        assert not errors, errors


def test_a_refused_calendar_says_why(orbit, tmp_path, world):  # noqa: F811
    orbit.fake({"caldav": {"password": "another-password"}})
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        connect(api, world)
        api("/api/calendars/refresh", {})
        page, errors = open_page(pw, api.url, path="/#/settings/mail")
        page.locator(".bad", has_text="iCloud").wait_for()
        assert not errors, errors
