"""The browser panel, sources under answers, the weather card and Settings → Internet in a real browser."""
from __future__ import annotations

import json

import pytest
from test_memory_api import server
from test_pc_e2e import pc_page, say
from test_phone_e2e import TS, paired_page
from test_web_api import ARTICLE, SECOND

playwright = pytest.importorskip("playwright.sync_api")
# The article's "Liveblog" link leads to the second fake page, so following links can be tested.
LINKED = ARTICLE.replace('href="/live"', 'href="/pages/zwei"')


@pytest.fixture(autouse=True)
def web(orbit, monkeypatch, tmp_path):
    port = orbit.ollama.rsplit(":", 1)[1]
    monkeypatch.setenv("ORBIT_TAILSCALE_FAKE", json.dumps(TS))
    monkeypatch.setenv("ORBIT_SEARCH_API", orbit.ollama)
    monkeypatch.setenv("ORBIT_WEATHER_API", orbit.ollama + "/weather")
    monkeypatch.setenv("ORBIT_GEO_API", orbit.ollama + "/geo")
    monkeypatch.setenv("ORBIT_WEB_ALLOW_HOSTS", f"127.0.0.1:{port}")
    orbit.fake({"reset": True, "loaded": []})
    page = lambda name: f"{orbit.ollama}/pages/{name}"  # noqa: E731
    orbit.fake({"pages": {"mond": {"html": LINKED}, "zwei": {"html": SECOND}},
                "search_results": [{"title": "Mond-Mission gestartet", "href": page("mond"), "body": "Die Rakete ist am Morgen gestartet."},
                                   {"title": "Zweiter Bericht", "href": page("zwei"), "body": "Noch ein Bericht."}]})
    yield page
    orbit.fake({"reset": True, "loaded": []})


def browser_heading(page):
    return page.locator(".tile[data-id=browser] .br-art h1")


def test_sources_open_in_the_browser_panel(orbit, tmp_path, web):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = pc_page(pw, api)
        bubble = say(page, "Such im Internet nach der Mond-Mission")
        assert "Quellen:" not in bubble.inner_text(), "the sources show as buttons, not as raw lines"
        bubble.get_by_role("button", name="1 Mond-Mission gestartet").click()
        browser_heading(page).wait_for()
        assert browser_heading(page).inner_text() == "Mond-Mission gestartet"
        tile = page.locator(".tile[data-id=browser]")
        assert tile.locator(".br-art h2").first.inner_text() == "Wie geht es weiter?"
        assert tile.locator(".br-art script").count() == 0 and "evil" not in tile.inner_text()

        tile.get_by_role("link", name="Liveblog").click()
        page.wait_for_function("document.querySelector('.tile[data-id=browser] .br-art h1')?.innerText === 'Zweiter Bericht zur Mission'")
        tile.get_by_role("button", name="Zurück").click()
        page.wait_for_function("document.querySelector('.tile[data-id=browser] .br-art h1')?.innerText === 'Mond-Mission gestartet'")
        tile.get_by_role("button", name="Vor").click()
        page.wait_for_function("document.querySelector('.tile[data-id=browser] .br-art h1')?.innerText === 'Zweiter Bericht zur Mission'")

        tile.locator("#brAddr").fill("Mond")
        tile.locator("#brAddr").press("Enter")
        tile.locator(".br-res").get_by_text("Mond-Mission gestartet").click()
        browser_heading(page).wait_for()
        assert orbit.fake()["searches"][-1] == "Mond"

        before = len(orbit.fake()["prompts"])
        tile.get_by_role("button", name="Fass diese Seite zusammen").click()
        page.wait_for_function("document.querySelector('#orbitChatLog').innerText.includes('Antwort auf: Fass diese Seite zusammen: ')")
        assert len(orbit.fake()["prompts"]) > before

        with page.expect_popup() as popup:
            tile.get_by_role("button", name="Originalseite").click()
        assert popup.value.url == web("mond")

        page.reload()
        page.wait_for_selector("#orbitChatLog .web-src button")
        assert page.locator("#orbitChatLog .orbit-chat-msg.assistant").first.get_by_role("button", name="2 Zweiter Bericht zur Mission").count() == 1
        page.keyboard.press("Alt+w")
        page.locator(".tile[data-id=browser]").get_by_text("Zuletzt gelesen").wait_for()
        assert page.locator(".tile[data-id=browser] .br-start button").first.inner_text().startswith("Mond-Mission gestartet")
        for theme in ("light", "dark"):
            page.evaluate(f"document.documentElement.dataset.theme='{theme}'")
            page.screenshot(path=str(tmp_path / f"browser-{theme}.png"))
        assert not errors, errors


def test_weather_card_location_and_settings(orbit, tmp_path, web):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900}, permissions=["geolocation"],
                                      geolocation={"latitude": 53.551086, "longitude": 9.993682})
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(api.url)
        page.wait_for_selector("#nav .nav")
        page.locator(".nav[data-id='tools']").first.click(force=True)
        card = page.locator("#wxBody")
        card.locator(".wx-now").get_by_text("Teils bewölkt").wait_for()
        assert card.locator(".wx-days li").count() == 5 and "Morgen" in card.inner_text()
        assert orbit.fake()["weather_asks"][-1] == [53.55, 9.99]

        page.locator(".tile[data-id=tools]").get_by_text("Websuche").click()
        page.locator(".tile[data-id=browser] #brAddr").wait_for()

        page.locator(".nav[data-id='sprechen']").first.click(force=True)
        page.wait_for_selector("#orbitChatInput")
        assert say(page, "Wie wird das Wetter morgen?").inner_text().endswith("Morgen an deinem Standort: Leichter Regen, 4 bis 9 °C, Regen 80 %.")

        page.keyboard.press("Alt+0")
        net = page.locator("#netSection")
        net.locator("#netMode button.on[data-v=device]").wait_for()
        assert net.locator("#netSearch").is_checked()
        net.locator("#netMode button[data-v=city]").click()
        net.locator("#netCity").fill("Atlantis")
        net.get_by_role("button", name="Übernehmen").click()
        net.get_by_text("Diese Stadt finde ich nicht.").wait_for()
        net.locator("#netCity").fill("Hamburg")
        net.locator("#netSearch").uncheck()
        net.get_by_role("button", name="Übernehmen").click()
        net.get_by_text("Gespeichert.").wait_for()
        assert api("/api/settings/internet")[1] == {"search": False, "weather_mode": "city", "city": "Hamburg"}
        searches = len(orbit.fake()["searches"])
        say(page, "Such im Internet nach Katzen")
        assert len(orbit.fake()["searches"]) == searches, "search is off"
        assert not errors, errors
        browser.close()


def test_phone_sees_sources_and_reads_pages(orbit, tmp_path, web):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, origin, errors = paired_page(pw, api)
        page.fill("#orbitChatInput", "Such im Internet nach der Mond-Mission")
        page.click("#orbitChatSend")
        page.get_by_role("button", name="1 Mond-Mission gestartet").click()
        page.locator(".tile[data-id=browser] .br-art h1").wait_for()
        page.keyboard.press("Alt+0")
        net = page.locator("#netSection")
        net.get_by_text("Ändern geht am PC.").wait_for()
        assert net.locator("#netSearch").is_disabled()
        assert page.locator("#netLog").is_hidden()
        page.screenshot(path=str(tmp_path / "phone-browser.png"))
        assert not errors, errors


def test_refused_location_asks_for_a_city(orbit, tmp_path, web):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
        page.add_init_script("""window.asked = 0; navigator.geolocation.getCurrentPosition = (ok, fail) => { window.asked++; setTimeout(() => fail({code: 1, message: 'denied'}), 50); };""")
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(api.url)
        page.wait_for_selector("#nav .nav")
        page.locator(".nav[data-id='tools']").first.click(force=True)
        page.locator("#wxBody").get_by_text("Standort nicht erlaubt. Trag unter Einstellungen → Internet eine Stadt ein.").wait_for()
        page.locator(".nav[data-id='sprechen']").first.click(force=True)
        page.wait_for_selector("#orbitChatInput")
        say(page, "Wie wird das Wetter morgen?")
        page.wait_for_timeout(300)
        texts = page.locator("#orbitChatLog .orbit-chat-msg.assistant").all_inner_texts()
        assert len(texts) == 1 and "Wo bist du gerade?" in texts[0], "a refused location is not asked for again"
        assert orbit.fake()["weather_asks"] == [] and page.evaluate("window.asked") == 1
        assert not errors, errors
        browser.close()
