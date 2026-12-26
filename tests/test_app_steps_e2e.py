"""What ORBIT does during an answer: its steps, its questions, found files and sources."""
from __future__ import annotations

import json

import pytest
from talk import say
from test_memory_api import server, wait
from test_app_e2e import ask, clean, no_overflow, open_page, ready, size  # noqa: F401
from test_app_mail_web_e2e import pages  # noqa: F401
from test_pc_api import APPS, FILES

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def pc(monkeypatch, tmp_path):
    state = tmp_path / "pc.json"
    state.write_text(json.dumps({"apps": APPS, "files": FILES, "packages": []}), encoding="utf-8")
    monkeypatch.setenv("ORBIT_PC_FAKE", str(state))
    return lambda: json.loads(state.read_text(encoding="utf-8")).get("calls", [])


def test_an_answered_question_stays_answered(orbit, tmp_path, pc):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, path="/#/chat")
        held = []
        page.route("**/api/history*", lambda r: held.append((r, r.fetch())))
        orbit.fake({"tool_calls": [["pc_power", {"action": "shutdown"}]]})
        ask(page, "Shut the PC down")
        no = page.get_by_role("region", name="ORBIT asks").get_by_role("button", name="No")
        no.wait_for()
        while not held:
            page.wait_for_timeout(50)
        # The finished chat is on its way and still calls the question open.
        with page.expect_response("**/api/pc/confirm"):
            no.click()
        page.wait_for_timeout(200)
        for route, answer in held:
            route.fulfill(response=answer)
        ready(page)
        page.wait_for_timeout(300)
        assert no.count() == 0
        assert not errors


def test_steps_questions_and_files(orbit, tmp_path, pc, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size, path="/#/chat")
        orbit.fake({"tool_calls": [["pc_power", {"action": "shutdown"}]]})
        ask(page, "Shut the PC down")
        box = page.get_by_role("region", name="ORBIT asks")
        box.get_by_role("button", name="No").click()
        ready(page)
        box.get_by_role("button", name="Yes").wait_for(state="hidden")
        assert not [c for c in pc() if c[0] == "power"]

        orbit.fake({"tool_calls": [["pc_power", {"action": "shutdown"}]]})
        ask(page, "Really shut it down")
        box.last.get_by_role("button", name="Yes").click()
        box.last.get_by_role("button", name="Keep the PC on").click()
        wait(lambda: "cancel_power" in [c[0] for c in pc()])

        orbit.fake({"tool_calls": [["pc_files", {"action": "find", "name": "Referat"}]]})
        ask(page, "Find the file Referat")
        files = page.get_by_role("list", name="Files")
        files.get_by_role("button", name="Open Referat alt.docx").click()
        page.get_by_text("Referat alt.docx is opening on the PC.").wait_for()
        assert ["open_path", [FILES[1]]] in pc()
        ready(page)
        no_overflow(page)
        page.reload()
        files.wait_for()
        say(orbit, api, "Find the file Referat", ("pc_files", {"action": "find", "name": "Referat"}), chat="other")
        files.get_by_role("button", name="Open Referat alt.docx").click()
        page.get_by_text("This list is old. Ask for the file again.").wait_for()

        orbit.fake({"tool_calls": [["pc_media", {"action": "screenshot"}]]})
        ask(page, "Take a screenshot")
        page.get_by_role("img", name="Screenshot of the PC").first.wait_for()
        step = page.get_by_role("list", name="Steps").last.locator("summary").first
        assert "Screenshot" in step.inner_text() and "done" in step.inner_text()
        assert not errors, errors


def test_sources(orbit, tmp_path, pages, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size, path="/#/chat")
        orbit.fake({"tool_calls": [["web_search", {"query": "Qwen"}]]})
        ask(page, "What is new about Qwen?")
        sources = page.get_by_role("region", name="Sources").or_(page.get_by_role("list", name="Sources")).or_(page.get_by_role("group", name="Sources"))
        sources.first.wait_for()
        ready(page)
        no_overflow(page)
        page.reload()
        sources.first.locator("a, button").first.click()
        page.wait_for_function("location.hash.startsWith('#/web/')")
        assert not errors, errors
