"""Settings: every section saves, survives a reload, and says what went wrong."""
from __future__ import annotations

import sqlite3

import pytest
from mail_world import point_at_fake, world  # noqa: F401
from test_mail_api import PASSWORD, box  # noqa: F401
from test_calendar_api import dav  # noqa: F401
from test_memory_api import server, wait
from test_app_e2e import nav, no_overflow, open_page, size  # noqa: F401
from test_app_mail_web_e2e import pages  # noqa: F401
from test_phone_e2e import paired_page
from test_telegram_api import TOKEN

playwright = pytest.importorskip("playwright.sync_api")


def section(page, name):
    back = page.get_by_role("button", name="All settings")
    if back.is_visible():
        back.click()
    page.locator(".list button", has_text=name).first.click()
    page.get_by_role("heading", name=name, exact=True, level=2).wait_for()


def test_model_and_context(orbit, tmp_path, llama, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        nav(page, "Settings")
        section(page, "Model")
        no_overflow(page)
        page.get_by_label("Context size").select_option("8192")
        wait(lambda: api("/api/engine")[1]["context_choice"] == 8192)
        page.get_by_role("switch", name="Think before answering").click()
        wait(lambda: api("/api/engine")[1]["think"])

        llama.use(api)
        page.reload()
        assert page.get_by_label("Context size").input_value() == "8192"
        assert page.get_by_role("radio", name="llama.cpp").is_checked() and "Qwen4-35B" in page.get_by_label("Model", exact=True).locator("option:checked").inner_text()
        page.route("**/api/engine/memory", lambda r: r.fulfill(json={"needs": {"8192": 30.2, "262144": 37.0, "1048576": 57.4}, "ram_gb": 31.9, "vram_gb": 8.0}))
        page.reload()
        page.get_by_text("need about 30 of the 40 GB").wait_for()
        assert "1,048,576 tokens, about 2,016 pages, 57 GB" in page.get_by_label("Context size").inner_text()
        page.get_by_label("Context size").select_option("262144")
        page.get_by_text("Close big programs").wait_for()
        page.get_by_label("Context size").select_option("1048576")
        page.get_by_text("It will probably not load").wait_for()
        no_overflow(page)
        page.get_by_label("Context size").select_option("8192")
        wait(lambda: api("/api/engine")[1]["context_choice"] == 8192)
        page.route("**/api/engine", lambda r: r.fulfill(json=(lambda e: {**e, "llama": {**e["llama"], "models": [{"path": "C:/x.gguf", "name": "x", "size": 1}]}})(r.fetch().json())))
        page.reload()
        assert page.get_by_label("Model", exact=True).locator("option:checked").inner_text() == "Qwen4-35B", "it is there, only not in a listed folder"
        page.unroute("**/api/engine")
        page.reload()
        page.get_by_role("button", name="Find the fastest setup").click()
        page.get_by_text("The best setup for this model is").wait_for(timeout=60_000)
        page.get_by_label("Folder with model files").fill("Z:/nothing here")
        page.get_by_role("button", name="Add folder").click()
        page.get_by_text("This folder does not exist.").wait_for()
        page.get_by_role("radio", name="Ollama Runs on this PC").click()
        wait(lambda: api("/api/engine")[1]["connection"] == "ollama")
        page.get_by_role("radio", name="Another program").click()
        page.get_by_text("ORBIT uses it once you save.").wait_for()
        assert api("/api/engine")[1]["connection"] == "ollama", "looking at it changes nothing yet"
        page.get_by_label("Address", exact=True).fill("https://api.example.com/v1")
        page.get_by_label("Model name").fill("big")
        page.get_by_label("Key, if").fill("test-key")
        page.get_by_role("button", name="Save").click()
        page.get_by_text("This address is on the internet.").wait_for()
        assert page.get_by_label("Key, if").input_value() == "" and api("/api/engine")[1]["openai"]["has_key"]
        no_overflow(page)
        assert not errors, errors


def test_the_small_sections(orbit, tmp_path, pages, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        api("/api/memory", {"text": "Likes tea"})
        page, errors = open_page(pw, api.url, size)
        nav(page, "Settings")
        section(page, "Brain")
        page.get_by_role("switch", name="Low detail").click()
        page.reload()
        assert page.get_by_role("switch", name="Low detail").get_attribute("aria-checked") == "true"

        section(page, "Memory")
        page.get_by_role("switch", name="Learn from chats").click()
        wait(lambda: api("/api/memory")[1]["auto"] is True)
        button = page.get_by_role("button", name="Forget everything")
        assert button.is_disabled() and page.get_by_text("Deletes all 1 facts").count() == 0
        page.get_by_label("Type “forget everything”").fill("Forget everything")
        button.click()
        wait(lambda: api("/api/memory")[1]["memories"] == [])

        section(page, "Reminders")
        page.get_by_label("Tasks and mails without a time").fill("07:15")
        wait(lambda: api("/api/settings/reminders")[1]["morning"] == "07:15")
        page.get_by_label("Appointments").select_option("60")
        wait(lambda: api("/api/settings/reminders")[1] == {"enabled": True, "morning": "07:15", "event_lead_min": 60})

        section(page, "Internet")
        page.get_by_role("switch", name="Search the web").click()
        wait(lambda: api("/api/settings/internet")[1]["search"] is False)
        page.get_by_label("Weather for").select_option("city")
        page.get_by_label("City").fill("Hamburg")
        page.get_by_role("button", name="Save").click()
        wait(lambda: api("/api/settings/internet")[1] == {"search": False, "weather_mode": "city", "city": "Hamburg"})
        with sqlite3.connect(next(tmp_path.rglob("orbit.db"))) as con:
            con.execute("INSERT INTO web_log(at,origin,query,pages) VALUES('2026-12-26T09:00:00+00:00','telegram','cats',1)")
        con.close()
        page.get_by_role("button", name="Show the last 100 searches").click()
        page.get_by_text("Telegram, 1 page read").wait_for()

        page.get_by_label("City").fill("Berl")
        page.get_by_role("switch", name="Search the web").click()
        wait(lambda: api("/api/settings/internet")[1]["search"] is True)
        assert page.get_by_label("City").input_value() == "Berl", "a half-typed city stays"

        section(page, "Backup")
        page.get_by_label("Folder, best on another drive").fill("nowhere")
        page.get_by_role("button", name="Save").click()
        page.locator(".bad").wait_for()
        page.get_by_label("Folder, best on another drive").fill(str(tmp_path.parent / "copies"))
        page.get_by_role("button", name="Save").click()
        page.get_by_text("Last backup").wait_for()
        page.get_by_role("button", name="Back up now").click()
        page.get_by_text("Backed up.", exact=True).wait_for()

        section(page, "Updates")
        api("/api/update/state", {"available": True, "version": "9.9.9", "notes": "Faster"})
        page.get_by_role("button", name="Install now").click()
        wait(lambda: api("/api/update")[1]["install_requested"])
        page.get_by_role("switch", name="Look for updates").click()
        wait(lambda: api("/api/update")[1]["update_check"] is False)
        no_overflow(page)
        assert not errors, errors


def test_accounts_calendars_and_telegram(orbit, tmp_path, world):  # noqa: F811
    orbit.fake({"tg_token": TOKEN})
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        point_at_fake(page, world)
        nav(page, "Mail")
        page.get_by_role("button", name="Open settings").click()
        page.get_by_role("button", name="Add an account").click()
        page.get_by_label("Mail address").fill("muneeb@icloud.com")
        page.get_by_label("App password").fill("falsch-falsch")
        page.get_by_role("button", name="Connect").click()
        page.locator(".bad").wait_for()
        assert page.get_by_label("Mail address").input_value() == "muneeb@icloud.com", "a refused form keeps what was typed"
        page.get_by_label("App password").fill(PASSWORD)
        page.get_by_role("button", name="Connect").click()
        page.get_by_role("button", name="Remove muneeb@icloud.com").wait_for()
        assert page.get_by_label("App password").count() == 0

        # The calendars of the account arrive a little later, without a reload.
        box = page.get_by_role("checkbox", name="Familie")
        box.wait_for()
        page.route("**/api/settings/calendars", lambda r: r.abort())
        box.click()
        page.locator(".bad", has_text="ORBIT does not answer").wait_for()
        assert box.is_checked(), "a refused change is not shown as done"
        page.unroute("**/api/settings/calendars")
        box.click()
        wait(lambda: any(not c["shown"] for c in api("/api/calendars")[1]["calendars"]))
        page.get_by_label("New appointments go to").select_option("")
        wait(lambda: api("/api/calendars")[1]["target"] is None)
        page.get_by_role("button", name="Add a Google calendar").click()
        page.get_by_label("Name", exact=True).fill("School")
        page.get_by_label("Secret address").fill(orbit.ollama + "/ics/schule")
        page.get_by_role("button", name="Add", exact=True).click()
        page.get_by_role("button", name="Remove School").click()
        page.get_by_role("button", name="Remove", exact=True).click()
        page.get_by_role("button", name="Remove School").wait_for(state="detached")
        assert not any(c["shown"] for c in api("/api/calendars")[1]["calendars"] if c["name"] == "Familie"), "the other choices stay"

        section(page, "Telegram")
        page.get_by_label("Key from BotFather").fill("nonsense")
        page.get_by_role("button", name="Connect").click()
        page.locator(".bad").wait_for()
        page.get_by_label("Key from BotFather").fill(TOKEN)
        page.get_by_role("button", name="Connect").click()
        page.get_by_role("heading", name="Connect your chat").wait_for()
        assert page.locator(".code").inner_text() == "/start " + api("/api/telegram")[1]["link_code"]
        page.get_by_role("switch", name="Telegram").click()
        wait(lambda: api("/api/telegram")[1]["enabled"] is False)
        assert not errors, errors


def test_another_mail_provider(orbit, tmp_path, world):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, path="/#/settings/mail")
        sent = []
        page.route("**/api/mail/accounts", lambda r: (sent.append(r.request.post_data_json), r.continue_()) if r.request.method == "POST" else r.continue_())
        page.get_by_role("button", name="Add an account").click()
        page.get_by_label("Provider").select_option("other")
        for label, value in (("Mail address", "me@example.org"), ("IMAP server", "127.0.0.1"), ("SMTP server", "127.0.0.1"), ("App password", "secret-1")):
            page.get_by_label(label, exact=True).fill(value)
        page.get_by_role("button", name="Connect").click()
        page.locator(".bad").wait_for()
        assert sent[0]["imap_port"] == 993 and "error 500" not in page.locator(".bad").inner_text()
        assert not errors, errors


def test_a_phone_cannot_change_the_model_or_accounts(orbit, tmp_path, world):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, origin, errors = paired_page(pw, api)
        page.goto(origin + "/#/settings/model")
        page.get_by_text("You can only change this at the PC.").wait_for()
        page.goto(origin + "/#/settings/mail")
        page.get_by_text("You can only change this at the PC.").wait_for()
        assert page.get_by_role("button", name="Add an account").count() == 0
        section(page, "Reminders")
        page.get_by_role("switch", name="Remind me").click()
        wait(lambda: api("/api/settings/reminders")[1]["enabled"] is False)
        assert not errors, errors
