"""PC, Memory, Skills, Timetable, Phone and Self-development."""
from __future__ import annotations

import json
import sqlite3

import pytest
from mail_world import TS
from talk import say
from test_memory_api import server, wait
from test_app_e2e import nav, no_overflow, open_page, size  # noqa: F401
from test_app_settings_e2e import section
from test_pc_api import APPS, FILES
from test_phone_api import pair
from test_skills_api import BRIEFE, install_zip, put_skill, skill_md
from test_skills_e2e import world  # noqa: F401
from test_untis_api import QR

playwright = pytest.importorskip("playwright.sync_api")
WEATHER = {"SKILL.md": skill_md("weather-api", "Asks a weather service.", orbit_hosts="api.weather.example", orbit_secrets="token@api.weather.example:X-Api-Key")}


def phone_page(pw, api):
    """The same screens, reached under a name that is not this PC's, with a connected phone."""
    port = api.url.rsplit(":", 1)[1]
    browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
    context = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce", is_mobile=True, has_touch=True)
    name, value = pair(api).split("=", 1)
    context.add_cookies([{"name": name, "value": value.split(";")[0], "domain": "pc.localhost", "path": "/"}])
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"http://pc.localhost:{port}/")
    page.wait_for_function("window.orbitScene")
    return page, errors


def test_pc(orbit, tmp_path, monkeypatch, size):  # noqa: F811
    state = tmp_path / "pc.json"
    state.write_text(json.dumps({"apps": APPS, "files": FILES, "packages": []}), encoding="utf-8")
    monkeypatch.setenv("ORBIT_PC_FAKE", str(state))
    monkeypatch.setenv("ORBIT_TAILSCALE_FAKE", json.dumps(TS))
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        nav(page, "PC")
        page.get_by_text("Nothing yet.").wait_for()
        say(orbit, api, "Take a screenshot", ("pc_media", {"action": "screenshot"}))
        page.get_by_text("Done", exact=True).wait_for(timeout=15_000)
        no_overflow(page)
        page.get_by_role("switch", name="Also from your phone").click()
        wait(lambda: api("/api/settings/pc")[1] == {"enabled": True, "remote": False, "full": False})
        page.get_by_role("switch", name="Control this PC").click()
        wait(lambda: api("/api/settings/pc")[1]["enabled"] is False)
        page.reload()
        assert page.get_by_role("switch", name="Control this PC").get_attribute("aria-checked") == "false"
        assert page.get_by_role("switch", name="Also from your phone").is_disabled()

        page.get_by_role("button", name="Open Spotify").click()
        box = page.get_by_label("Your message")
        assert box.input_value() == "Open Spotify"
        box.fill("My own words")
        nav(page, "PC")
        page.get_by_role("button", name="Take a screenshot").click()
        assert box.input_value() == "My own words\nTake a screenshot", "what was typed is not lost"
        assert not errors, errors


def test_a_fact_on_a_touch_screen(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        for text in ("Plays chess", "Likes green tea"):
            api("/api/memory", {"text": text})
        page, errors = open_page(pw, api.url, (390, 844), path="/#/memory", has_touch=True, is_mobile=True)
        page.get_by_text("Plays chess").wait_for()
        change, forget = (page.get_by_role("button", name=f"{word} Plays chess") for word in ("Change", "Forget"))
        assert not change.is_visible() and not forget.is_visible()
        page.get_by_role("button", name="More for Plays chess").tap()
        change.wait_for()
        assert not page.get_by_role("button", name="Change Likes green tea").is_visible()
        no_overflow(page)
        forget.tap()
        page.get_by_role("group", name="Forget this?").get_by_role("button", name="Forget").tap()
        page.get_by_text("Plays chess").wait_for(state="detached")
        assert [f["text"] for f in api("/api/memory")[1]["memories"]] == ["Likes green tea"] and not errors


def test_memory(orbit, tmp_path, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        nav(page, "Memory")
        page.get_by_text("ORBIT has not noted anything about you yet.").wait_for()
        page.get_by_label("Something ORBIT should remember").fill("Likes green tea")
        page.get_by_role("button", name="Remember").click()
        change = page.get_by_role("button", name="Change Likes green tea")
        change.focus()
        page.wait_for_function("getComputedStyle(document.activeElement.closest('.acts')).opacity === '1'")
        change.click()
        page.get_by_label("This fact").fill("Likes black tea")
        page.get_by_role("button", name="Save").click()
        page.get_by_text("Likes black tea", exact=True).wait_for()
        assert [f["text"] for f in api("/api/memory")[1]["memories"]] == ["Likes black tea"]

        say(orbit, api, "When does the train to Dortmund leave?", chat="train")
        search = page.get_by_label("Search facts, old chats and notes")
        search.fill("Dortmund")
        page.get_by_role("button", name="Dortmund").first.click()
        page.get_by_role("heading", name="When does the train").wait_for()
        assert "#/chat/train" in page.url
        page.go_back()
        page.get_by_label("Search facts, old chats and notes").fill("qqqq zzzz")
        page.get_by_text("Nothing found for").wait_for()
        page.get_by_label("Search facts, old chats and notes").fill("black tea")
        page.get_by_role("heading", name="Facts").wait_for()
        page.get_by_role("button", name="Forget Likes black tea").click()
        page.get_by_role("group", name="Forget this?").get_by_role("button", name="Forget").click()
        page.get_by_role("button", name="Change Likes black tea").wait_for(state="detached")
        wait(lambda: api("/api/memory")[1]["memories"] == [])
        no_overflow(page)

        number = api("/api/memory", {"text": "Plays chess"})[1]["id"]
        page.goto(api.url + f"/#/memory/{number}")
        page.reload()
        page.locator("li.here", has_text="Plays chess").wait_for()
        page.goto(api.url + "/#/memory/99999")
        page.reload()
        page.wait_for_function("location.hash === '#/memory'")
        assert not errors, errors


def test_skills(orbit, tmp_path, world, size):  # noqa: F811
    put_skill(world / ".claude" / "skills" / "briefe", BRIEFE)
    put_skill(world / ".codex" / "skills" / "weather-api", WEATHER)
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        nav(page, "Settings")
        section(page, "Skills")
        page.get_by_text("No skill yet.").wait_for()
        page.get_by_role("button", name="From Claude or Codex").click()
        page.get_by_role("checkbox", name="briefe").check()
        page.get_by_role("checkbox", name="weather-api").check()
        page.get_by_role("button", name="Next").click()
        # One after the other, each with its own yes.
        page.get_by_role("heading", name="Install briefe").wait_for()
        page.get_by_role("button", name="Cancel").click()
        page.get_by_role("heading", name="Install weather-api").wait_for()
        page.get_by_text("It may read from these websites and send them what the job needs: api.weather.example.").wait_for()
        page.get_by_text("token (only for api.weather.example)").wait_for()
        assert api("/api/skills")[1]["skills"] == []
        page.get_by_role("button", name="Install").click()
        page.get_by_text("weather-api is installed.").wait_for()
        assert [s["name"] for s in api("/api/skills")[1]["skills"]] == ["weather-api"]

        page.get_by_role("button", name="Open weather-api").click()
        page.get_by_label("Key token").fill("geheim")
        page.get_by_role("button", name="Save key").click()
        page.get_by_text("The key is saved.").wait_for()
        assert page.get_by_label("Key token").input_value() == "" and page.get_by_label("Key token").get_attribute("placeholder") == "Saved"
        page.get_by_label("More websites it may use").fill("other.example")
        page.get_by_role("button", name="Save websites").click()
        page.get_by_role("heading", name="weather-api would be able to do more").wait_for()
        page.get_by_role("button", name="Cancel").click()
        assert page.get_by_label("More websites it may use").input_value() == ""
        page.get_by_label("More websites it may use").fill("other.example")
        page.get_by_role("button", name="Save websites").click()
        # Somebody else gives it one more website while this is on the screen.
        page.route("**/api/skills/weather-api", lambda r: (api("/api/skills/weather-api", {"hosts": ["other.example", "third.example"], "confirm": True}), page.unroute("**/api/skills/weather-api"),
                                                           r.continue_(post_data=json.dumps({**r.request.post_data_json, "hosts": ["other.example", "third.example", "fourth.example"]}))))
        page.get_by_role("button", name="Allow").click()
        page.get_by_text("Its rights have changed in the meantime.").wait_for()
        page.get_by_text("third.example, fourth.example").wait_for()
        assert "fourth.example" not in api("/api/skills/weather-api")[1]["perms"]["hosts"]
        page.get_by_role("button", name="Allow").click()
        page.get_by_text("api.weather.example, other.example").wait_for()
        no_overflow(page)
        page.get_by_role("button", name="All skills").click()

        page.get_by_role("button", name="Write one").click()
        page.get_by_label("Name, in small").fill("my-letters")
        page.get_by_label("When ORBIT should use it").fill("Writes letters")
        page.get_by_label("Instructions").fill("Keep it short.")
        page.get_by_role("button", name="Save").click()
        page.get_by_text("my-letters is saved").wait_for()
        page.get_by_role("switch", name="my-letters").click()
        wait(lambda: not next(s for s in api("/api/skills")[1]["skills"] if s["name"] == "my-letters")["enabled"])
        with page.expect_download() as got:
            page.get_by_role("link", name="Share my-letters").click()
        assert got.value.suggested_filename == "my-letters.zip"
        page.get_by_role("button", name="Remove my-letters").click()
        page.get_by_role("group", name="Remove this skill").get_by_role("button", name="Remove").click()
        wait(lambda: [s["name"] for s in api("/api/skills")[1]["skills"]] == ["weather-api"])

        page.get_by_role("button", name="From GitHub").click()
        page.get_by_label("Address of the skill").fill("https://example.com/no")
        page.get_by_role("button", name="Next").click()
        page.get_by_role("alert").wait_for()
        assert not errors, errors


def test_timetable(orbit, tmp_path, world, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        nav(page, "Settings")
        section(page, "Timetable")
        page.get_by_label("Text of the QR code").fill("nonsense")
        page.get_by_role("button", name="Connect").click()
        page.get_by_role("alert").wait_for()
        page.get_by_label("Text of the QR code").fill(QR)
        page.get_by_role("button", name="Connect").click()
        page.get_by_text("Connected. Your lessons are in the calendar.").wait_for()
        assert api("/api/untis")[1]["set_up"]
        page.reload()
        page.get_by_role("button", name="Read it again").click()
        page.get_by_text("Up to date.").wait_for()
        page.get_by_role("button", name="Disconnect WebUntis").click()
        page.get_by_role("button", name="Disconnect").click()
        page.get_by_label("Text of the QR code").wait_for()
        assert not api("/api/untis")[1]["set_up"]
        page.get_by_role("button", name="Type it in by hand").click()
        page.get_by_label("Server").wait_for()
        no_overflow(page)
        assert not errors, errors


def test_phone_setup_at_the_pc(orbit, tmp_path, monkeypatch, size):  # noqa: F811
    monkeypatch.setenv("ORBIT_TAILSCALE_FAKE", json.dumps(TS))
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        nav(page, "Settings")
        section(page, "Phone")
        page.get_by_text("No phone yet.").wait_for()
        page.get_by_role("button", name="Add a phone").click()
        picture = page.get_by_role("img", name="QR code")
        picture.wait_for()
        assert page.evaluate("img => img.decode().then(() => img.naturalWidth > 0)", picture.element_handle())
        code = page.locator(".code").inner_text().replace(" ", "")
        assert code == api("/api/phone")[1]["pairing"]["code"]
        api("/api/phone/pair", {"code": code, "name": "My iPhone"})
        page.get_by_text("My iPhone").wait_for(timeout=10_000)
        page.locator(".code").wait_for(state="detached")
        no_overflow(page)
        page.get_by_role("button", name="Remove My iPhone").click()
        page.get_by_role("group", name="Remove this phone?").get_by_role("button", name="Remove").click()
        page.get_by_text("No phone yet.").wait_for()
        assert not errors, errors


@pytest.mark.parametrize("problem, says", [("missing", "Tailscale is not installed"), ("stopped", "not connected"), ("https_off", "allow a secure address once")])
def test_phone_setup_says_what_tailscale_needs(orbit, tmp_path, monkeypatch, problem, says):
    monkeypatch.setenv("ORBIT_TAILSCALE_FAKE", json.dumps({**TS, "problem": problem, "enable_url": "https://login.tailscale.com/f/serve"}))
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, path="/#/settings/phone")
        # Only the answer to "Add a phone" knows about the address; looking again finds nothing wrong.
        page.route("**/api/phone", lambda r: r.fulfill(json={"devices": [], "pairing": {"code": "123456", "expires_at": "2099-01-01 10:00:00"}, "tailscale": {**TS, "problem": None if problem == "https_off" else problem}}))
        page.get_by_role("button", name="Add a phone").or_(page.get_by_role("button", name="New code")).click()
        page.get_by_text(says).wait_for()
        page.wait_for_timeout(4000)
        assert page.get_by_text(says).is_visible() and page.locator(".code").count() == 0
        assert not errors, errors


def test_on_the_phone(orbit, tmp_path, world):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        install_zip(api, BRIEFE, "briefe")
        page, errors = phone_page(pw, api)
        nav(page, "PC")
        page.get_by_text("kept at the PC").wait_for()
        assert page.get_by_role("switch").count() == 0
        nav(page, "Settings")
        section(page, "Skills")
        page.get_by_role("switch", name="briefe").wait_for()
        assert page.get_by_role("switch", name="briefe").is_disabled() and page.get_by_role("button", name="Remove").count() == 0
        page.get_by_role("button", name="Open briefe").click()
        assert page.get_by_label("Websites it may use").is_disabled()
        section(page, "Timetable")
        page.get_by_text("You can set it up at the PC.").wait_for()
        section(page, "Phone")
        page.get_by_text("This phone is connected as").wait_for()
        assert not errors, errors


def test_self_development(orbit, tmp_path, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        with sqlite3.connect(next(tmp_path.rglob("orbit.db"))) as con:
            con.execute("INSERT INTO dev_runs(id,status,started_at,cycles_completed,summary) VALUES('r1','paused_user_back','2026-12-26T09:00:00+00:00',2,'You are back.')")
            con.execute("INSERT INTO dev_cycles(run_id,cycle_no,status,started_at,finished_at,summary) VALUES('r1',1,'accepted',datetime('now'),datetime('now'),'A clearer error text')")
        page, errors = open_page(pw, api.url, size, path="/#/settings/development")
        page.get_by_role("heading", name="Paused, because you came back").wait_for()
        page.get_by_text("Steps of this run").click()
        page.get_by_text("Step 1, kept").wait_for()
        page.get_by_label("Minutes without use").fill("30")
        page.get_by_role("button", name="Save").click()
        page.get_by_text("Saved.").wait_for()
        assert api("/api/system")[1]["selfdev"]["idle_minutes"] == 30
        page.get_by_label("GitHub address").fill("ftp://no")
        page.get_by_role("button", name="Save").click()
        page.get_by_role("alert").wait_for()
        no_overflow(page)
        page.get_by_label("Minutes without use").fill("90")
        page.get_by_role("button", name="Save").click()
        page.wait_for_timeout(500)
        assert api("/api/system")[1]["selfdev"]["idle_minutes"] == 30, "a refused change changes nothing"
        assert not errors, errors
