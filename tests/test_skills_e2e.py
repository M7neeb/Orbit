"""Skills in the chat, and WebUntis with its lessons in the calendar."""
from __future__ import annotations

import json

import pytest
from mail_world import TS
from test_app_e2e import ask, nav, open_page, ready
from test_memory_api import server
from test_skills_api import BRIEFE, install_zip
from test_untis_api import QR

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def world(orbit, tmp_path, monkeypatch):
    port = orbit.ollama.rsplit(":", 1)[1]
    monkeypatch.setenv("ORBIT_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("ORBIT_SECRETS_FILE", str(tmp_path / "secrets.json"))
    monkeypatch.setenv("ORBIT_GITHUB_API", orbit.ollama + "/github")
    monkeypatch.setenv("ORBIT_UNTIS_URL", orbit.ollama + "/untis/WebUntis/")
    monkeypatch.setenv("ORBIT_UNTIS_MIN_GAP_S", "0")
    monkeypatch.setenv("ORBIT_WEB_ALLOW_HOSTS", f"127.0.0.1:{port}")
    monkeypatch.setenv("ORBIT_TAILSCALE_FAKE", json.dumps(TS))
    orbit.fake({"reset": True, "loaded": []})
    orbit.fake({"untis": {"weekend": True}})
    yield tmp_path / "home"
    orbit.fake({"reset": True, "loaded": []})


def test_a_used_skill_is_named(orbit, tmp_path, world):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        install_zip(api, BRIEFE, "briefe")
        page, errors = open_page(pw, api.url, path="/#/chat")
        orbit.fake({"tool_calls": [["use_skill", {"name": "briefe", "request": "A letter to Lisa"}]]})
        ask(page, "Write a letter to Lisa")
        step = page.get_by_role("list", name="Steps").get_by_text("briefe").first
        step.wait_for()
        ready(page)
        page.reload()
        step.wait_for()
        assert not errors, errors


def test_lessons_are_in_the_calendar(orbit, tmp_path, world):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, path="/#/settings/timetable")
        page.get_by_label("Text of the QR code").fill(QR)
        page.get_by_role("button", name="Connect").click()
        page.get_by_text("Connected. Your lessons are in the calendar.").wait_for()
        assert "JBSWY3DPEHPK3PXP" not in page.content()
        lesson = next(e for e in api("/api/plan")[1]["events"] if e["title"] == "Mathematik")
        page.goto(f"{api.url}/#/calendar/{lesson['date']}")
        page.locator("li", has_text="Mathematik").first.wait_for()
        page.locator("li", has_text="112").first.wait_for()
        nav(page, "Tasks")
        assert not errors, errors


def test_webuntis_by_hand_with_two_children(orbit, tmp_path, world):
    orbit.fake({"untis": {**orbit.fake()["untis"], "parent": True,
                          "children": [{"id": 501, "firstName": "Ali", "lastName": "Khan"}, {"id": 502, "firstName": "Sara", "lastName": "Khan"}]}})
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, path="/#/settings/timetable")
        page.get_by_role("button", name="Type it in by hand").click()
        for label, value in (("Server", "nessa.webuntis.com"), ("School", "gym-muster"), ("User name", "muneeb.khan"), ("Key", "JBSW Y3DP EHPK 3PXP")):
            page.get_by_label(label, exact=True).fill(value)
        page.get_by_role("button", name="Connect").click()
        page.get_by_role("heading", name="Ali Khan").wait_for()
        page.get_by_label("Whose timetable").select_option("502")
        page.get_by_role("heading", name="Sara Khan").wait_for()
        assert api("/api/untis")[1]["child"] == 502
        assert not errors, errors
