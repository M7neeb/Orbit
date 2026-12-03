"""Drives the dashboard in a real browser, at desktop and phone width."""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")

REPO = Path(__file__).resolve().parents[1]
SHOTS = Path(os.environ.get("ORBIT_SCREENSHOTS", REPO / "dist" / "screenshots"))


@pytest.mark.parametrize("width,height,name", [(1440, 900, "desktop"), (390, 844, "phone")])
def test_dashboard_screens_and_chat(orbit, width, height, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        # The map loads tiles from the internet; block that so the test never goes online.
        page.route("http*://**", lambda r: r.continue_() if r.request.url.startswith(orbit.url) else r.abort())
        page.goto(orbit.url)
        page.wait_for_selector("#nav .nav")

        for nav_id in page.eval_on_selector_all(".nav[data-id]", "els => els.map(e => e.dataset.id)"):
            page.locator(f".nav[data-id='{nav_id}']").first.click(force=True)
            page.wait_for_timeout(250)
        assert not errors, errors
        # With many panels open the work area must stay on screen and scroll by itself,
        # otherwise everything below the first screen is unreachable on a phone.
        box = page.evaluate("(() => { const r = document.querySelector('#ws').getBoundingClientRect(); return [r.top, r.bottom, innerHeight]; })()")
        assert box[0] >= 0 and box[1] <= box[2] + 1, box

        page.locator(".nav[data-id='sprechen']").first.click(force=True)
        page.wait_for_selector("#orbitChatInput")
        page.wait_for_function("document.querySelector('#orbitChatState').textContent === 'Lokal verbunden'")
        page.fill("#orbitChatInput", f"Hallo vom {name}")
        page.click("#orbitChatSend")
        page.wait_for_function(f"(t => t.includes('Antwort auf: Hallo vom {name}') || t.includes('ORBIT-Fehler'))(document.querySelector('#orbitChatLog').innerText)")
        assert f"Antwort auf: Hallo vom {name}" in page.inner_text("#orbitChatLog"), page.inner_text("#orbitChatLog")
        assert page.inner_text("#orbitChatState") == "Bereit"
        assert page.evaluate("document.documentElement.scrollWidth") <= width + 1
        page.screenshot(path=str(SHOTS / f"chat-{name}.png"))
        assert not errors, errors
        browser.close()


def test_chat_history_is_stored(orbit):
    with urllib.request.urlopen(f"{orbit.url}/api/history?conversation_id=main&limit=100") as r:
        messages = json.load(r)["messages"]
    texts = [m["content"] for m in messages]
    assert any(t.startswith("Antwort auf: Hallo vom") for t in texts)


def test_settings_screen_and_problem_banner(orbit):
    orbit.fake({"loaded": ["testmodell:latest"], "vram_share": 0.5, "reset": True})
    try:
        with playwright.sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("http*://**", lambda r: r.continue_() if r.request.url.startswith(orbit.url) else r.abort())
            page.goto(orbit.url)
            banner = page.locator("#orbitProblems")
            banner.wait_for(state="visible")
            assert "50 % im Grafikspeicher" in banner.inner_text()

            page.locator("#settings").click()
            # The simple view hides the technical settings until "Alle" is chosen.
            assert not page.is_visible("#orbitCtxSelect")
            page.click("#modeSeg button[data-v=experte]")
            page.wait_for_function("document.querySelectorAll('#orbitHw dt').length >= 4")
            assert "grossmodell:latest" in page.inner_text("#orbitAdvSelect")
            assert "testmodell:latest" not in page.inner_text("#orbitAdvSelect")
            page.select_option("#orbitCtxSelect", "8192")
            page.click("#orbitCtxSave")
            page.wait_for_function("document.querySelector('#orbitCtxInfo').textContent.includes('Gespeichert')")
            page.select_option("#orbitAdvSelect", "grossmodell:latest")
            page.click("#orbitAdvSave")
            page.wait_for_function("document.querySelector('#orbitAdvInfo').textContent.includes('grossmodell')")
            assert page.is_checked("#orbitAutoDev") is False
            page.check("#orbitAutoDev")
            page.fill("#orbitIdleMin", "30")
            page.click("#orbitDevSave")
            page.wait_for_function("document.querySelector('#orbitDevInfo').textContent.startsWith('Gespeichert')")
            assert "Git gefunden" in page.inner_text("#orbitDevInfo")
            page.screenshot(path=str(SHOTS / "settings-desktop.png"), full_page=True)
            assert not errors, errors
            browser.close()
        system = orbit.api("/api/system")[1]
        assert system["num_ctx"] == 8192 and system["advanced_model"] == "grossmodell:latest"
        assert (system["selfdev"]["auto_dev"], system["selfdev"]["idle_minutes"]) == (True, 30)
    finally:
        orbit.api("/api/settings/selfdev", {"auto_dev": False, "idle_minutes": 15})
        orbit.fake({"loaded": [], "vram_share": 1.0})
        orbit.api("/api/models/advanced", {"model": None})
        orbit.api("/api/settings/context", {"num_ctx": "auto"})


def test_development_panel(orbit):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("http*://**", lambda r: r.continue_() if r.request.url.startswith(orbit.url) else r.abort())
        page.goto(orbit.url)
        page.locator('.nav[data-id="entwicklung"]').first.click()
        page.wait_for_function("document.querySelector('#devSummary')?.textContent.includes('übernommen ·')")
        assert page.locator("#devStep").is_visible()
        assert "Werkstatt" in page.inner_text(".orbit-dev-note")
        page.screenshot(path=str(SHOTS / "development-desktop.png"), full_page=True)
        assert not errors, errors
        browser.close()


def test_message_sent_while_history_still_loads(orbit):
    # On a busy PC the history can take a while; a message sent meanwhile must go out and stay visible.
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        held: list = []
        page.route("**/api/history*", lambda route: held.append(route))
        page.route("http*://**", lambda r: r.continue_() if r.request.url.startswith(orbit.url) else r.abort())
        page.goto(orbit.url)
        page.wait_for_function("document.querySelector('#orbitChatState')?.textContent === 'Lokal verbunden'")
        page.fill("#orbitChatInput", "Schnell geschrieben")
        page.click("#orbitChatSend")
        page.wait_for_function("document.querySelector('#orbitChatLog').innerText.includes('Antwort auf: Schnell geschrieben')", timeout=15000)
        for route in held:
            route.continue_()
        page.wait_for_function("!document.querySelector('#orbitChatLog .orbit-chat-empty')")
        page.wait_for_timeout(500)
        text = page.inner_text("#orbitChatLog")
        assert text.count("Antwort auf: Schnell geschrieben") == 1, text
        assert text.rstrip().endswith("Antwort auf: Schnell geschrieben"), text
        assert not errors, errors
        browser.close()


def test_update_bar_and_settings(orbit):
    orbit.api("/api/update/state", {"available": True, "version": "9.9.1", "notes": "- Chat schneller\n- Fehler behoben", "state": "idle", "error": None})
    try:
        with playwright.sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 390, "height": 844})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("http*://**", lambda r: r.continue_() if r.request.url.startswith(orbit.url) else r.abort())
            page.goto(orbit.url)
            bar = page.locator("#orbitUpdate")
            bar.wait_for(state="visible")
            assert "ORBIT 9.9.1 ist da." in bar.inner_text() and "Chat schneller" in bar.inner_text()
            page.screenshot(path=str(SHOTS / "update-phone.png"))
            page.click("#orbitUpdateNow")
            page.wait_for_function("document.querySelector('#orbitUpdate').innerText.includes('Update wird vorbereitet')")
            assert orbit.api("/api/update")[1]["install_requested"] is True
            orbit.api("/api/update/state", {"state": "downloading", "progress": 55})
            page.wait_for_function("document.querySelector('#orbitUpdate').innerText.includes('55 %')", timeout=10000)

            page.locator(".nav[data-id='einstellungen']").first.click(force=True)
            page.wait_for_function("document.querySelector('#orbitVersionInfo')?.textContent.includes('verfügbar: 9.9.1')")
            assert page.is_checked("#orbitAutoUpdate")
            # Must say what the app really does: fixes install only after 15 idle minutes.
            assert "15 Minuten ruht" in page.inner_text("label:has(#orbitAutoUpdate)")
            page.uncheck("#orbitAutoUpdate")
            page.click("#orbitUpdateSave")
            page.wait_for_function("document.querySelector('#orbitUpdateInfo').textContent.includes('fragt')")
            assert orbit.api("/api/update")[1]["auto_update"] is False
            # Turning checks off hides the offer and disables the install choice.
            assert page.is_checked("#orbitUpdateCheck")
            page.uncheck("#orbitUpdateCheck")
            assert page.is_disabled("#orbitAutoUpdate")
            page.click("#orbitUpdateSave")
            page.wait_for_function("document.querySelector('#orbitUpdateInfo').textContent.includes('sucht nicht')")
            page.evaluate("refreshUpdate()")
            bar.wait_for(state="hidden")
            page.reload()
            page.locator(".nav[data-id='einstellungen']").first.click(force=True)
            page.wait_for_function("document.querySelector('#orbitVersionInfo')?.textContent.includes('Installiert')")
            assert not page.is_checked("#orbitUpdateCheck"), "the choice survives a restart"
            assert not errors, errors
            browser.close()
        assert orbit.api("/api/update")[1]["update_check"] is False
    finally:
        orbit.api("/api/update/state", {"available": False, "version": None, "notes": None, "state": "idle", "progress": None})
        orbit.api("/api/settings/update", {"auto_update": True, "update_check": True})


def test_hidden_parts_stay_hidden(orbit):
    # The update bar and other rows use display:flex; that must not override the hidden attribute.
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.route("http*://**", lambda r: r.continue_() if r.request.url.startswith(orbit.url) else r.abort())
        page.goto(orbit.url)
        page.wait_for_function("document.querySelector('#orbitChatState')?.textContent !== 'Verbinde …'")
        page.wait_for_timeout(500)
        assert page.locator("#orbitUpdate").get_attribute("hidden") is not None
        assert not page.is_visible("#orbitUpdate")
        browser.close()


def test_memory_screen(orbit, tmp_path):
    orbit.api("/api/memory/forget-all", {"confirm": "ALLES LÖSCHEN"})
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width, height in ((1440, 900), (390, 844)):
            page = browser.new_page(viewport={"width": width, "height": height})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("http*://**", lambda r: r.continue_() if r.request.url.startswith(orbit.url) else r.abort())
            page.goto(orbit.url)
            # Every screen needs its menu button; a new one must not push another out.
            ids = page.eval_on_selector_all(".nav", "els => els.map(e => e.dataset.id)")
            assert set(ids) == set(page.evaluate("NAV.map(n => n[0])")), ids
            page.locator(".nav[data-id='gedaechtnis']").first.click(force=True)
            page.wait_for_function("document.querySelector('#memState')?.textContent.includes('Suche nach Bedeutung ist an')")
            assert not page.is_visible("#memSetupRow"), "meaning search is on, nothing to set up"
            if width == 1440:
                page.fill("#memNew", "Der Nutzer schreibt am 12.12. eine Klausur in Mathe.")
                page.press("#memNew", "Enter")
                page.wait_for_function("document.querySelector('#memList').innerText.includes('Klausur in Mathe')")
                page.fill("#memNew", "<b>Der Nutzer hat eine Katze.</b>")
                page.click("#memAdd")
                page.wait_for_function("document.querySelector('#memList').innerText.includes('<b>Der Nutzer hat eine Katze.</b>')")
                assert page.locator("#memList b").count() == 0, "text is shown as text, not as HTML"

                page.fill("#memSearch", "Prüfung")
                page.wait_for_function("document.querySelector('#memResults').innerText.includes('Klausur in Mathe')")
                assert "Katze" not in page.inner_text("#memResults")

                row = page.locator("#memList li", has_text="Katze")
                row.get_by_role("button", name="Ändern").click()
                editor = page.locator("#memList li input.add")
                editor.fill("Der Nutzer hat zwei Katzen.")
                editor.press("Enter")
                page.wait_for_function("document.querySelector('#memList').innerText.includes('zwei Katzen')")

                row = page.locator("#memList li", has_text="zwei Katzen")
                row.get_by_role("button", name="Löschen").click()
                row.get_by_role("button", name="Wirklich löschen?").click()
                page.wait_for_function("!document.querySelector('#memList').innerText.includes('Katzen')")

                page.fill("#bkDir", str(tmp_path / "Sicherung"))
                page.click("#bkSave")
                page.wait_for_function("document.querySelector('#bkInfo').textContent.includes('1 Sicherungen')")
                page.fill("#bkDir", "Sicherung")
                page.click("#bkSave")
                page.wait_for_function("document.querySelector('#bkInfo').textContent.includes('ganzen Pfad')")
                page.reload()
                page.locator(".nav[data-id='gedaechtnis']").first.click(force=True)
                page.wait_for_function("document.querySelector('#memList')?.innerText.includes('Klausur in Mathe')")
            page.screenshot(path=str(SHOTS / f"memory-{width}.png"), full_page=True)
            assert not errors, errors
            page.close()
        page = browser.new_page()
        page.goto(orbit.url)
        page.locator(".nav[data-id='gedaechtnis']").first.click(force=True)
        page.wait_for_selector("#memWipe")
        page.fill("#memWipe", "ALLES LÖSCHEN")
        page.click("#memWipeGo")
        page.wait_for_function("document.querySelector('#memWipeInfo').textContent.includes('1 Einträge gelöscht')")
        browser.close()
    assert orbit.api("/api/memory")[1]["memories"] == []
    orbit.api("/api/settings/backup", {})


def test_look_settings_and_shortcuts(orbit):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900}, color_scheme="light")
        errors: list[str] = []
        outside: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def only_orbit(route):
            if route.request.url.startswith(orbit.url):
                return route.continue_()
            outside.append(route.request.url)
            return route.abort()

        page.route("http*://**", only_orbit)
        page.goto(orbit.url)
        page.wait_for_selector("#nav .nav")
        theme = "document.documentElement.dataset.theme"
        assert page.evaluate(theme) == "light", "follows Windows by default"
        assert page.evaluate("document.fonts.check('16px Spectral')")

        page.keyboard.press("Alt+0")
        page.wait_for_selector("#themeSeg")
        page.click("#themeSeg button[data-v=dark]")
        assert page.evaluate(theme) == "dark"
        assert not page.is_visible("#orbitHw")
        page.click("#modeSeg button[data-v=experte]")
        assert page.is_visible("#orbitHw")

        page.reload()
        page.wait_for_selector("#nav .nav")
        assert page.evaluate(theme) == "dark", "the choice survives a restart"
        assert page.evaluate("document.documentElement.dataset.mode") == "experte"

        page.keyboard.press("Alt+8")
        page.wait_for_selector("#memList")
        page.keyboard.press("Alt+8")
        assert page.locator(".tile[data-id=gedaechtnis]").count() == 1, "a second press does not open it twice"

        page.locator("#settings").click()
        page.click("#layoutReset")
        ids = page.eval_on_selector_all(".tile", "els => els.map(e => e.dataset.id)")
        assert ids == ["sprechen", "entwicklung"], ids
        page.wait_for_timeout(300)
        assert not errors, errors
        assert not outside, outside
        browser.close()
