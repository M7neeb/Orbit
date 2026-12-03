"""The phone side in a real browser: Home Screen guide, pairing, chat, reminders, offline, and the Handy settings."""
from __future__ import annotations

import datetime as dt
import json

import pytest
from test_memory_api import server

playwright = pytest.importorskip("playwright.sync_api")

IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1")
TS = {"installed": True, "running": True, "url": "https://orbit-pc.tail1a2b.ts.net", "problem": None, "enable_url": None}


@pytest.fixture(autouse=True)
def clean(orbit, monkeypatch):
    monkeypatch.setenv("ORBIT_TAILSCALE_FAKE", json.dumps(TS))
    orbit.fake({"reset": True, "loaded": []})
    yield
    orbit.fake({"reset": True, "loaded": []})


def phone_page(pw, api, standalone=True):
    """A browser that reaches ORBIT under a Tailscale-like name, so ORBIT treats it as a phone."""
    # *.localhost reaches this machine and counts as secure for the browser, but ORBIT sees a name
    # that is not its own, just like the Tailscale address.
    origin = "http://pc.localhost:" + api.url.rsplit(":", 1)[1]
    browser = pw.chromium.launch()
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, user_agent=IPHONE_UA, is_mobile=True, has_touch=True)
    if standalone:
        ctx.add_init_script("Object.defineProperty(navigator, 'standalone', {get: () => true})")
    # Headless Chrome answers "denied"; a phone that was never asked says "default".
    ctx.add_init_script("if (window.Notification) Object.defineProperty(Notification, 'permission', {get: () => 'default'})")
    page = ctx.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    return page, origin, errors


def paired_page(pw, api):
    page, origin, errors = phone_page(pw, api)
    page.goto(origin + "/")
    code = api("/api/phone/code", {})[1]["code"]
    page.fill("#pairCode", code)
    page.click("#pairGo")
    page.get_by_role("button", name="Später").click()
    page.wait_for_selector(".tile[data-id=sprechen]")
    return page, origin, errors


def test_iphone_safari_shows_the_home_screen_guide_first(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, origin, errors = phone_page(pw, api, standalone=False)
        page.goto(origin + "/")
        page.get_by_text("Zum Home-Bildschirm").first.wait_for()
        assert page.locator("#pairCode").count() == 0, "pairing in Safari would be lost on the iPhone"
        assert page.locator(".tile").count() == 0
        assert not errors, errors


def test_pair_in_the_app_then_chat_and_tasks(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, origin, errors = phone_page(pw, api)
        page.goto(origin + "/")
        page.fill("#pairCode", "000000" if api("/api/phone/code", {})[1]["code"] != "000000" else "111111")
        page.click("#pairGo")
        page.get_by_text("Code falsch oder abgelaufen").wait_for()
        page.fill("#pairCode", api("/api/phone/code", {})[1]["code"])
        assert page.input_value("#pairName") == "iPhone"
        page.click("#pairGo")
        page.get_by_role("button", name="Benachrichtigungen erlauben").wait_for()
        page.get_by_role("button", name="Später").click()
        ids = page.eval_on_selector_all(".tile", "els => els.map(e => e.dataset.id)")
        assert ids == ["sprechen", "aufgaben"], ids
        page.fill("#orbitChatInput", "Aufgabe: Milch kaufen morgen")
        page.click("#orbitChatSend")
        page.locator(".tile[data-id=aufgaben] li.task", has_text="Milch kaufen").wait_for()
        page.reload()
        page.wait_for_selector(".tile[data-id=sprechen]")
        assert page.locator("#pairCode").count() == 0, "still paired after a restart of the app"
        assert [d["name"] for d in api("/api/phone")[1]["devices"]] == ["iPhone"]
        page.keyboard.press("Alt+0")
        page.wait_for_selector("#themeSeg")
        assert page.locator("#phoneSection").count() == 0 or not page.is_visible("#phoneSection"), "phones cannot pair phones"
        assert page.is_visible("#pushSection")
        assert not errors, errors


def test_reminder_bar_from_a_notification(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, origin, errors = paired_page(pw, api)
        when = dt.datetime.now() - dt.timedelta(minutes=1)
        task = api("/api/plan/tasks", {"title": "Referat", "due_date": when.date().isoformat(), "due_time": when.strftime("%H:%M")})[1]
        page.goto(f"{origin}/?reminder=task:{task['id']}")
        bar = page.locator("#reminderBar")
        bar.get_by_text("Referat").wait_for()
        bar.get_by_role("button", name="Erledigt").click()
        bar.wait_for(state="hidden")
        assert next(t for t in api("/api/plan")[1]["tasks"] if t["id"] == task["id"])["done_at"]
        assert page.evaluate("location.search") == ""
        other = api("/api/plan/tasks", {"title": "Lernen"})[1]
        page.goto(f"{origin}/?reminder=task:{other['id']}")
        page.locator("#reminderBar").get_by_role("button", name="In 1 Stunde").click()
        page.locator("#reminderBar").wait_for(state="hidden")
        assert next(t for t in api("/api/plan")[1]["tasks"] if t["id"] == other["id"])["snooze_until"]
        assert not errors, errors


def test_offline_message(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, origin, errors = paired_page(pw, api)
        page.route("**/api/**", lambda r: r.abort())
        page.reload()
        page.get_by_text("ORBIT auf dem PC ist gerade nicht erreichbar").wait_for()


def test_manifest_and_service_worker(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, origin, errors = phone_page(pw, api)
        page.goto(origin + "/")
        get = "async p => { const r = await fetch(p); return [r.status, r.headers.get('content-type'), await r.text()] }"
        status, kind, text = page.evaluate(get, "/manifest.webmanifest")
        assert status == 200 and kind.startswith("application/manifest+json")
        data = json.loads(text)
        assert (data["name"], data["display"], data["start_url"]) == ("ORBIT", "standalone", "/")
        for icon in data["icons"]:
            assert page.evaluate(get, icon["src"])[0] == 200
        status, kind, _ = page.evaluate(get, "/sw.js")
        assert status == 200 and "javascript" in kind
        page.wait_for_function("navigator.serviceWorker.controller !== null || navigator.serviceWorker.ready.then(() => true)")
        assert page.evaluate("navigator.serviceWorker.getRegistration().then(r => !!r)")
        assert page.locator("link[rel=apple-touch-icon]").count() == 1


def test_handy_settings_on_the_pc(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page = pw.chromium.launch().new_page(viewport={"width": 1440, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(api.url)
        page.wait_for_selector("#nav .nav")
        page.keyboard.press("Alt+0")
        section = page.locator("#phoneSection")
        section.get_by_role("button", name="Handy verbinden").click()
        section.locator("img.qr").wait_for()
        code = section.locator("#phoneCode").inner_text().replace(" ", "")
        assert len(code) == 6 and code.isdigit()
        assert "orbit-pc.tail1a2b.ts.net" in section.inner_text()
        api("/api/phone/code", {})
        from test_phone_api import pair
        pair(api, "Pixel")
        section.get_by_role("button", name="Aktualisieren").click()
        row = section.locator("li", has_text="Pixel")
        row.wait_for()
        row.get_by_role("button", name="Entfernen").click()
        row.get_by_role("button", name="Wirklich entfernen?").click()
        row.wait_for(state="detached")
        assert api("/api/phone")[1]["devices"] == []
        assert not errors, errors


def test_handy_settings_explain_a_missing_tailscale(orbit, tmp_path, monkeypatch):
    monkeypatch.setenv("ORBIT_TAILSCALE_FAKE", json.dumps({**TS, "installed": False, "running": False, "url": None, "problem": "missing"}))
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page = pw.chromium.launch().new_page(viewport={"width": 1440, "height": 900})
        page.goto(api.url)
        page.wait_for_selector("#nav .nav")
        page.keyboard.press("Alt+0")
        section = page.locator("#phoneSection")
        section.get_by_text("tailscale.com/download").wait_for()
        section.get_by_role("button", name="Handy verbinden").click()
        section.get_by_text("nicht installiert").first.wait_for()
        assert section.locator("img.qr").count() == 0
