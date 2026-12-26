"""ORBIT on a connected phone: starting without the PC, the Home Screen entry, mail, web pages and tasks from the chat."""
from __future__ import annotations

import json

import pytest
from mail_world import TS, world  # noqa: F401
from test_calendar_api import dav  # noqa: F401
from test_mail_api import box, connect  # noqa: F401
from test_memory_api import server, wait

playwright = pytest.importorskip("playwright.sync_api")

IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1")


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
    browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, user_agent=IPHONE_UA, is_mobile=True, has_touch=True, reduced_motion="reduce")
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
    page.get_by_label("Code").fill(api("/api/phone/code", {})[1]["code"])
    page.get_by_role("button", name="Connect").click()
    page.get_by_role("button", name="Not now").click()
    page.wait_for_function("window.orbitScene")
    return page, origin, errors


def test_home_screen_entry_and_offline_start(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, origin, errors = paired_page(pw, api)
        get = "async p => { const r = await fetch(p); return [r.status, r.headers.get('content-type'), await r.text()] }"
        status, kind, text = page.evaluate(get, page.locator("link[rel=manifest]").get_attribute("href"))
        assert status == 200 and kind.startswith("application/manifest+json")
        data = json.loads(text)
        assert (data["name"], data["display"], data["start_url"]) == ("ORBIT", "standalone", "/")
        for icon in [*(i["src"] for i in data["icons"]), page.locator("link[rel=apple-touch-icon]").get_attribute("href")]:
            assert page.evaluate(get, icon)[0] == 200
        page.wait_for_function("navigator.serviceWorker.ready.then(() => true)")
        page.reload()
        page.wait_for_function("navigator.serviceWorker.controller !== null")
        kept = "caches.open('orbit-shell-2').then(c => c.keys()).then(k => k.map(r => new URL(r.url).pathname))"
        assert {"/", "/static/next/app.js", "/static/next/index.css"} <= set(page.evaluate(kept))
        # The PC is off now. The page still comes up and says what is wrong.
        api.stop()
        page.reload()
        page.get_by_role("heading", name="The PC does not answer").wait_for()
        assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(0, 0, 0)", "the styles are kept too"
        assert not errors, errors


def test_mail_shows_one_thing_at_a_time(orbit, tmp_path, world):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        connect(api, world)
        wait(lambda: len(api("/api/mail")[1]["mails"]) == 2)
        page, origin, errors = paired_page(pw, api)
        page.goto(origin + "/?panel=mails")
        rows = page.locator(".list li button")
        rows.filter(has_text="Noten").click()
        page.get_by_role("paragraph").filter(has_text="Die Noten sind da.").wait_for()
        assert rows.first.is_hidden()
        page.go_back()
        rows.first.wait_for()
        page.goto(origin + "/#/settings/mail")
        page.get_by_text("You can only change this at the PC.").wait_for()
        assert page.get_by_label("App password").count() == 0
        assert not errors, errors
