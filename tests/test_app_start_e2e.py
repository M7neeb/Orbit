"""The way in: connecting a phone, the first start, messages from ORBIT, and the quick search."""
from __future__ import annotations

import datetime as dt

import pytest
from test_memory_api import server, wait
from test_app_e2e import ask, clean, nav, no_overflow, open_page, ready, size  # noqa: F401
from test_phone_e2e import clean as tailscale  # noqa: F401
from test_phone_e2e import phone_page

playwright = pytest.importorskip("playwright.sync_api")
TODAY = dt.date.today().isoformat()


def test_iphone_browser_shows_the_home_screen_first(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, origin, errors = phone_page(pw, api, standalone=False)
        page.goto(origin + "/")
        page.get_by_text("Add to Home Screen").wait_for()
        assert page.get_by_label("Code").count() == 0, "a phone connected in Safari would be unknown again in the app"
        no_overflow(page)
        assert not errors, errors


def test_connect_a_phone_and_lose_it_again(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, origin, errors = phone_page(pw, api)
        page.goto(origin + "/#/tasks")
        code = api("/api/phone/code", {})[1]["code"]
        page.wait_for_function("navigator.serviceWorker.getRegistration().then(r => !!r)")  # notifications are asked for next
        page.get_by_label("Code").fill("12")
        page.get_by_role("button", name="Connect").click()
        page.get_by_text("The code has six digits.").wait_for()
        page.get_by_label("Code").fill("000000" if code != "000000" else "111111")
        page.get_by_role("button", name="Connect").click()
        page.get_by_text("This code is wrong or too old.").wait_for()
        assert page.get_by_label("Name of this phone").input_value() == "iPhone"
        page.get_by_label("Code").fill(code[:3] + " " + code[3:])
        page.get_by_role("button", name="Connect").click()
        page.get_by_role("button", name="Not now").click()
        page.get_by_role("heading", name="Tasks").first.wait_for()
        page.reload()
        page.get_by_role("heading", name="Tasks").first.wait_for()
        assert page.get_by_role("button", name="Not now").count() == 0, "asked once, not at every start"
        phone = api("/api/phone")[1]["devices"][0]
        api(f"/api/phone/devices/{phone['id']}", method="DELETE")
        # The page asks when the phone is picked up, otherwise every 30 seconds.
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        page.get_by_role("heading", name="Connect this phone").wait_for(timeout=70_000)
        assert not errors, errors


def test_the_pc_is_off(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, origin, errors = phone_page(pw, api)
        page.route("**/api/**", lambda r: r.abort())
        page.goto(origin + "/")
        page.get_by_role("heading", name="The PC does not answer").wait_for()
        assert page.get_by_role("navigation").count() == 0
        page.unroute("**/api/**")
        page.get_by_role("heading", name="Connect this phone").wait_for()
        assert not errors, errors


def test_first_start_leads_to_a_model(orbit, tmp_path, size):  # noqa: F811
    with server(orbit, tmp_path, default_model=None) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        page.get_by_role("heading", name="Welcome to ORBIT").wait_for()
        assert page.get_by_role("region", name="From ORBIT").count() == 0, "the welcome already says it"
        no_overflow(page)
        nav(page, "Tasks")
        news = page.get_by_role("region", name="From ORBIT")
        news.get_by_text("No model is chosen yet.").wait_for()
        news.get_by_role("button", name="Open settings").click()
        page.get_by_role("heading", name="Model").first.wait_for()
        assert not errors, errors


def test_problems_and_updates_are_said(orbit, tmp_path, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        api("/api/plan/tasks", {"title": "Buy bread"})
        page, errors = open_page(pw, api.url, size, path="/#/tasks")
        page.get_by_text("Buy bread").wait_for()
        state = {"problems": [{"code": "git_missing", "level": "warning", "text": "Git is missing, so ORBIT cannot improve itself.", "fix": "Install it from git-scm.com."}]}
        update = {"desktop": True, "available": True, "version": "9.9.9", "state": "idle", "progress": None, "install_requested": False}
        asked = []
        page.route("**/api/health", lambda r: r.fulfill(json=state))
        page.route("**/api/update", lambda r: r.fulfill(json=update))
        page.route("**/api/update/install", lambda r: (asked.append(1), update.update(state="downloading", progress=40), r.fulfill(json={"ok": True})))
        page.reload()
        news = page.get_by_role("region", name="From ORBIT")
        news.get_by_text("Git is missing").wait_for()
        no_overflow(page)
        news.get_by_role("button", name="Hide").click()
        news.get_by_text("ORBIT 9.9.9 is ready.").wait_for()
        news.get_by_role("button", name="Install").click()
        news.get_by_text("Downloading the update, 40%").wait_for()
        assert asked == [1]
        page.route("**/api/**", lambda r: r.abort())
        news.get_by_text("ORBIT does not answer.").wait_for(timeout=15000)
        page.unroute("**/api/**")
        news.get_by_text("ORBIT does not answer.").wait_for(state="detached", timeout=15000)
        assert not errors, errors


def test_a_tapped_reminder(orbit, tmp_path, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        first = api("/api/plan/tasks", {"title": "Hand in the essay", "due_date": TODAY, "due_time": "08:00"})[1]["id"]
        second = api("/api/plan/tasks", {"title": "Call grandma", "due_date": TODAY, "due_time": "09:00"})[1]["id"]
        page, errors = open_page(pw, api.url, size, path=f"/?reminder=task:{first}")
        news = page.get_by_role("region", name="From ORBIT")
        news.get_by_text("Hand in the essay").wait_for()
        if size[0] < 760:
            assert page.locator(".ask").bounding_box()["y"] + page.locator(".ask").bounding_box()["height"] <= news.bounding_box()["y"], "the message covers the question box"
        assert "reminder" not in page.url, "a reload must not bring it back"
        news.get_by_role("button", name="Done").click()
        news.get_by_text("Hand in the essay").wait_for(state="detached")
        assert next(t for t in api("/api/plan")[1]["tasks"] if t["id"] == first)["done_at"]
        # The plan does not answer at first; the reminder still comes.
        page.route("**/api/plan", lambda r: (page.unroute("**/api/plan"), r.abort()))
        page.goto(f"{api.url}/?reminder=task:{second}")
        news.get_by_role("button", name="In 1 hour").click()
        news.get_by_text("Call grandma").wait_for(state="detached")
        assert not next(t for t in api("/api/plan")[1]["tasks"] if t["id"] == second)["done_at"]
        page.goto(f"{api.url}/?reminder=task:99999")
        page.wait_for_timeout(600)
        assert news.get_by_role("button", name="Done").count() == 0
        page.goto(f"{api.url}/?panel=mails")
        page.wait_for_function("location.hash.startsWith('#/mail')")
        page.goto(f"{api.url}/?panel=kalender")
        page.wait_for_function("location.hash.startsWith('#/calendar')")
        assert not errors, errors


def test_plans_of_an_old_version_move_in_once(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        page.evaluate("""day => { localStorage.setItem('orbit.appts.v1', JSON.stringify([{id: 3, t: 'Zahnarzt', d: day, h: '10:00'}, {id: 9, t: 'Chess club', d: day, h: '15:00'}]));
            localStorage.setItem('orbit.tasks', JSON.stringify([{t: 'Backup prüfen'}, {t: 'Water the plants'}])); }""", TODAY)
        page.reload()
        wait(lambda: api("/api/plan")[1]["tasks"])
        page.wait_for_function("localStorage.getItem('orbit.tasks') === null && localStorage.getItem('orbit.appts.v1') === null")
        page.reload()
        page.wait_for_timeout(500)
        plan = api("/api/plan")[1]
        assert page.evaluate("localStorage.getItem('orbit.tasks.moved')"), "a copy is kept"
        page.evaluate("localStorage.setItem('orbit.tasks', '[{broken')")
        page.reload()
        page.wait_for_timeout(500)
        assert page.evaluate("localStorage.getItem('orbit.tasks')") == "[{broken", "what cannot be read is not thrown away"
        assert [t["title"] for t in plan["tasks"]] == ["Water the plants"] and [e["title"] for e in plan["events"]] == ["Chess club"]
        assert not errors, errors


def test_quick_search(orbit, tmp_path, size):  # noqa: F811
    small = size[0] < 760
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        api("/api/plan/notes", {"title": "Packing list", "body": "Tent and the blue lantern"})
        api("/api/plan/tasks", {"title": "Repair the lantern"})
        api("/api/plan/events", {"title": "Lantern walk", "date": TODAY, "time": "18:00"})
        api("/api/memory", {"text": "Owns a lantern from 1920"})
        api("/api/plan/events", {"title": "Tax return", "date": "2024-05-31"})
        page, errors = open_page(pw, api.url, size, path="/#/chat")
        ask(page, "How do I clean brass?")
        ready(page)
        box, field = page.get_by_role("dialog", name="Search"), page.get_by_role("combobox", name="Search everything")

        def search(words):
            if small:
                page.get_by_role("button", name="More").click()
                page.get_by_role("group", name="More").get_by_role("button", name="Search").click()
            else:
                page.keyboard.press("Control+k")
            field.wait_for()
            assert field.evaluate("e => e === document.activeElement"), "typing works at once"
            field.fill(words)

        search("lantern")
        hits = box.get_by_role("option")
        for title in ("Packing list", "Repair the lantern", "Lantern walk", "Owns a lantern from 1920"):
            hits.filter(has_text=title).wait_for()
        no_overflow(page)
        hits.filter(has_text="Packing list").click()
        page.wait_for_function("location.hash.startsWith('#/notes/')")
        assert box.count() == 0
        search("tax return")
        hits.filter(has_text="2024").click()
        page.wait_for_function("location.hash === '#/calendar/2024-05-31'")
        page.route("**/api/memory/search*", lambda r: (page.wait_for_timeout(1200), r.continue_()))
        search("nothing like this")
        page.keyboard.press("Enter")
        assert box.count() == 1 and page.get_by_role("option", selected=True).count() == 0, "no question goes out while the search still runs"
        page.get_by_role("option", selected=True).filter(has_text="Ask ORBIT").wait_for()
        page.unroute("**/api/memory/search*")
        page.keyboard.press("Escape")
        search("lantern walk")
        page.wait_for_function("document.querySelector('[role=option] b')?.textContent === 'Lantern walk'")
        page.keyboard.press("Enter")
        page.wait_for_function("location.hash.startsWith('#/calendar/')")
        search("brass")
        hits.filter(has_text="brass").filter(has_not_text="Ask ORBIT").first.wait_for()
        page.keyboard.press("Escape")
        box.wait_for(state="detached")
        search("skills")
        hits.filter(has_text="Setting").first.wait_for()
        page.keyboard.press("ArrowDown")
        page.keyboard.press("ArrowUp")
        page.keyboard.press("Enter")
        page.wait_for_function("location.hash === '#/settings/skills'")
        search("why is the sky blue")
        page.get_by_role("option", selected=True).filter(has_text="Ask ORBIT").wait_for()
        page.keyboard.press("Enter")
        page.wait_for_function("location.hash.startsWith('#/chat')")
        page.locator("main, body").first.get_by_text("why is the sky blue").first.wait_for()
        ready(page)
        assert not errors, errors
