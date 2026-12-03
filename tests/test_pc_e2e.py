"""PC control in a real browser: the question with its buttons, screenshots, found files and the settings."""
from __future__ import annotations

import json

import pytest
from test_memory_api import server
from test_pc_api import APPS, FILES
from test_phone_e2e import TS, paired_page

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(autouse=True)
def clean(orbit, monkeypatch, tmp_path):
    monkeypatch.setenv("ORBIT_TAILSCALE_FAKE", json.dumps(TS))
    state = tmp_path / "pc.json"
    state.write_text(json.dumps({"apps": APPS, "files": FILES, "packages": []}), encoding="utf-8")
    monkeypatch.setenv("ORBIT_PC_FAKE", str(state))
    orbit.fake({"reset": True, "loaded": []})
    yield lambda: json.loads(state.read_text(encoding="utf-8")).get("calls", [])
    orbit.fake({"reset": True, "loaded": []})


def say(page, text):
    before = page.locator("#orbitChatLog .orbit-chat-msg.assistant").count()
    page.fill("#orbitChatInput", text)
    page.click("#orbitChatSend")
    page.wait_for_function(f"document.querySelectorAll('#orbitChatLog .orbit-chat-msg.assistant').length > {before}")
    return page.locator("#orbitChatLog .orbit-chat-msg.assistant").last


def pc_page(pw, api):
    page = pw.chromium.launch().new_page(viewport={"width": 1440, "height": 900})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(api.url)
    page.wait_for_selector("#nav .nav")
    page.locator(".nav[data-id='sprechen']").first.click(force=True)
    page.wait_for_selector("#orbitChatInput")
    return page, errors


def check_chat(page, calls):
    bubble = say(page, "Fahr den PC herunter")
    assert "PC in 30 Sekunden herunterfahren?" in bubble.inner_text()
    bubble.get_by_role("button", name="Abbrechen").click()
    bubble.get_by_text("Abgebrochen. Nichts passiert.").wait_for()
    assert bubble.get_by_role("button", name="Ja, ausführen").count() == 0, "the question is answered"

    bubble = say(page, "Ruhezustand")
    bubble.get_by_role("button", name="Ja, ausführen").click()
    bubble.get_by_text("Der PC geht in den Ruhezustand.").wait_for()

    bubble = say(page, "Starte den PC neu")
    bubble.get_by_role("button", name="Ja, ausführen").click()
    stop = bubble.get_by_role("button", name="Herunterfahren abbrechen")
    stop.click()
    bubble.get_by_text("Herunterfahren abgebrochen. Der PC bleibt an.").wait_for()

    bubble = say(page, "Mach einen Screenshot")
    image = bubble.locator("img")
    image.wait_for()
    assert page.evaluate("img => img.complete && img.naturalWidth > 0", image.element_handle())

    bubble = say(page, "Such die Datei Referat")
    assert "Referat alt.docx" in bubble.inner_text() and "C:\\Users\\M\\Schule" in bubble.inner_text()
    bubble.get_by_role("button", name="Öffnen").nth(1).click()
    page.wait_for_function("document.querySelector('#orbitChatLog').innerText.includes('Ich öffne „Referat alt.docx“.')")
    names = [c[0] for c in calls()]
    assert names.count("power") == 2 and "cancel_power" in names and ["open_path", [FILES[1]]] in calls()


def test_pc_chat_buttons_and_settings(orbit, tmp_path, clean):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = pc_page(pw, api)
        check_chat(page, clean)

        say(page, "Fahr den PC herunter")
        page.keyboard.press("Alt+0")
        chat = page.locator("#orbitChatLog")
        chat.get_by_role("button", name="Öffnen").nth(1).wait_for(timeout=5000)
        assert chat.get_by_role("button", name="Ja, ausführen").count() == 1, "opening a panel keeps the open question"
        section = page.locator("#pcSection")
        section.get_by_text("Zuletzt gemacht").wait_for()
        section.get_by_text("Ruhezustand").first.wait_for()
        assert "abgebrochen" in section.inner_text() and "PC" in section.inner_text()
        section.get_by_label("PC-Steuerung an").uncheck()
        section.get_by_role("button", name="Übernehmen").click()
        section.get_by_text("Gespeichert.").wait_for()
        assert api("/api/settings/pc")[1] == {"enabled": False, "remote": True}
        assert "Die PC-Steuerung ist aus." in say(page, "Öffne Steam").inner_text()
        assert not errors, errors


def test_pc_chat_buttons_on_the_phone(orbit, tmp_path, clean):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, origin, errors = paired_page(pw, api)
        page.wait_for_selector("#orbitChatInput")
        check_chat(page, clean)
        page.keyboard.press("Alt+0")
        page.wait_for_selector(".orbit-settings")
        assert page.locator("#pcSection").is_hidden(), "the switches are only on the PC"
        assert not errors, errors
