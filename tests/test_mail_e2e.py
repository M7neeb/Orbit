"""Mail and outside calendars in a real browser: settings, the inbox, the send check, chat cards and Termine."""
from __future__ import annotations

import json

import pytest
from test_calendar_api import fake_events, ics, stamp, tomorrow
from test_calendar_api import dav  # noqa: F401  (fixture)
from test_dashboard_e2e import SHOTS
from test_mail_api import PASSWORD, box, connect, note  # noqa: F401  (box is a fixture)
from test_memory_api import server, wait
from test_pc_e2e import pc_page, say
from test_phone_e2e import TS, paired_page

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def world(orbit, tmp_path, monkeypatch, dav):  # noqa: F811
    port = orbit.ollama.rsplit(":", 1)[1]
    monkeypatch.setenv("ORBIT_WEB_ALLOW_HOSTS", f"127.0.0.1:{port}")
    monkeypatch.setenv("ORBIT_TAILSCALE_FAKE", json.dumps(TS))
    dav.box.add(note("Treffen", text="Hallo Muneeb,\nder Plan steht hier: https://example.org/plan.\nLisa", message_id="<treffen-1@example.org>"))
    dav.box.add(note("Noten", sender="Schule <info@schule.de>", text="Die Noten sind da."))
    orbit.fake({"caldav": {"events": {"home": {"a.ics": ics("a", stamp(tomorrow(), 14), "Zahnarzt", "LOCATION:Praxis")},
                                      "shared": {"f.ics": ics("f", stamp(tomorrow(), 18), "Familienessen")}},
                           "ics": {"schule": ics("g1", stamp(tomorrow(), 8), "Mathe-Klausur")["ics"]}}})
    return dav


def point_at_fake(page, fake):
    """The settings form sends no servers for iCloud; in the test they are the fake ones on this machine."""
    account = fake.account()

    def handle(route):
        if route.request.method != "POST":
            return route.continue_()
        body = {**json.loads(route.request.post_data), **{k: account[k] for k in ("imap_host", "imap_port", "smtp_host", "smtp_port")}}
        route.continue_(post_data=json.dumps(body))
    page.route("**/api/mail/accounts", handle)


def open_panel(page, panel_id):
    page.locator(f".nav[data-id='{panel_id}']").first.click(force=True)
    return page.locator(f".tile[data-id={panel_id}]")


def test_mail_and_calendars_on_the_pc(orbit, tmp_path, world):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = pc_page(pw, api)
        point_at_fake(page, world)

        mails = open_panel(page, "mail")
        mails.get_by_text("Noch kein Mailkonto").wait_for()
        mails.get_by_role("button", name="Konto hinzufügen").click()
        section = page.locator("#mailSection")
        section.wait_for()
        assert "appleid.apple.com" in section.locator("#mailGuide").inner_text()
        section.locator("#mailAddress").fill("muneeb@icloud.com")
        section.locator("#mailName").fill("Muneeb Khan")
        section.locator("#mailPassword").fill("falsch-falsch")
        section.locator("#mailSave").click()
        section.get_by_text("Anmeldung abgelehnt").wait_for()
        section.locator("#mailPassword").fill(PASSWORD)
        section.locator("#mailSave").click()
        section.get_by_text("Verbunden.").wait_for()
        section.locator("#mailAccounts").get_by_text("muneeb@icloud.com").wait_for()
        section.locator("#calList").get_by_text("Familie").wait_for()
        assert section.locator("#calTarget").input_value() != "", "new appointments go to iCloud"

        section.locator("#gcalName").fill("Schule")
        section.locator("#gcalUrl").fill(orbit.ollama + "/ics/schule")
        section.locator("#gcalAdd").click()
        section.get_by_text("Hinzugefügt.").wait_for()
        section.locator("#calList").get_by_text("Google").wait_for()

        for other in ("einstellungen", "entwicklung"):
            page.locator(f".tile[data-id={other}] .x").click()
        mails = open_panel(page, "mail")
        rows = mails.locator(".ml-row")
        wait(lambda: rows.count() == 2)
        assert mails.locator(".ml-row:not(.seen)").count() == 2
        mails.locator("#mlSearch").fill("Noten")
        wait(lambda: rows.count() == 1)
        mails.locator("#mlSearch").fill("")
        wait(lambda: rows.count() == 2)
        rows.filter(has_text="Treffen").click()
        reading = mails.locator(".ml-read")
        reading.get_by_text("der Plan steht hier").wait_for()
        link = reading.locator("a")
        assert link.inner_text() == "https://example.org/plan", "the full stop is not part of the link"
        assert reading.locator("script, img, iframe").count() == 0
        assert mails.locator(".ml-row.seen").count() == 1
        assert mails.locator("#mlSearch").is_visible() and reading.locator("h2").is_visible(), "an opened mail starts at its top"
        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            page.wait_for_timeout(400)  # the colours fade over
            page.screenshot(path=str(SHOTS / f"mail-{scheme}.png"))
        page.emulate_media(color_scheme="light")

        reading.get_by_role("button", name="Antworten").click()
        form = mails.locator(".ml-form")
        assert form.locator("[name=subject]").input_value() == "Re: Treffen"
        assert "lisa@example.org" in form.locator("[name=to]").input_value()
        form.locator("[name=text]").fill("Passt mir gut.")
        form.get_by_role("button", name="Entwurf prüfen").click()
        check = mails.locator(".ml-check")
        check.get_by_text("Vor dem Senden").wait_for()
        assert "muneeb@icloud.com" in check.inner_text() and world.box.sent == [], "nothing goes out before the tap"
        page.screenshot(path=str(SHOTS / "mail-check.png"))
        world.box.down = True
        check.get_by_role("button", name="Senden").click()
        check.get_by_text("Nicht gesendet").wait_for()
        world.box.down = False
        check.get_by_role("button", name="Senden").click()
        mails.get_by_text("Gesendet an").wait_for()
        assert len(world.box.sent) == 1 and b"In-Reply-To: <treffen-1@example.org>" in world.box.sent[0]["raw"]

        open_panel(page, "sprechen")
        bubble = say(page, "Schreib eine Mail an Lisa: Bin gleich da.")
        assert "Senden?" in bubble.inner_text()
        bubble.get_by_role("button", name="Ändern").click()
        form = page.locator(".tile[data-id=mail] .ml-form")
        form.wait_for()
        assert "Bin gleich da." in form.locator("[name=text]").input_value()
        assert "lisa@example.org" in form.locator("[name=to]").input_value()
        open_panel(page, "sprechen")
        bubble = page.locator("#orbitChatLog .orbit-chat-msg.assistant").filter(has_text="Senden?").last
        bubble.get_by_text("Dieser Entwurf geht nicht mehr raus.").wait_for()
        assert bubble.get_by_role("button", name="Senden").count() == 0, "the unedited draft cannot go out next to the edited one"
        assert len(world.box.sent) == 1

        cal = open_panel(page, "kalender")
        zahnarzt = cal.locator(".ap", has_text="Zahnarzt")
        zahnarzt.wait_for()
        assert "Privat" in zahnarzt.locator(".src").inner_text()
        assert "Familie" in cal.locator(".ap", has_text="Familienessen").inner_text()
        assert "Schule" in cal.locator(".ap", has_text="Mathe-Klausur").inner_text()
        cal.locator(".ap", has_text="Familienessen").click()
        cal.get_by_text("ORBIT zeigt ihn nur an").wait_for()
        assert cal.locator("[data-evform]").count() == 0

        zahnarzt.click()
        form = cal.locator("[data-evform]")
        assert form.locator("select[name=lead]").count() == 0, "the iPhone reminds for iCloud appointments"
        form.get_by_role("button", name="Löschen").click()
        ask = cal.locator(".plan-ask")
        ask.wait_for()
        ask.get_by_role("button", name="Abbrechen").click()
        cal.get_by_text("Der Termin bleibt.").wait_for()
        assert len(fake_events(orbit)) == 1

        quick = cal.locator("#evQuick")
        quick.fill("Kino morgen 20 Uhr")
        quick.press("Enter")
        cal.locator(".ap", has_text="Kino").wait_for()
        assert len(fake_events(orbit)) == 2 and "Privat" in cal.locator(".ap", has_text="Kino").inner_text()
        cal.locator(".ap", has_text="Familienessen").scroll_into_view_if_needed()
        page.screenshot(path=str(SHOTS / "termine-calendars.png"))

        for other in ("sprechen", "kalender", "mail"):
            page.locator(f".tile[data-id={other}] .x").click()
        open_panel(page, "einstellungen")
        page.locator("#mailSection").scroll_into_view_if_needed()
        page.screenshot(path=str(SHOTS / "settings-mail.png"))
        assert not errors, errors


def test_mail_on_the_phone(orbit, tmp_path, world):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        connect(api, world)
        wait(lambda: len(api("/api/mail")[1]["mails"]) == 2)
        page, origin, errors = paired_page(pw, api)
        page.goto(origin + "/?panel=mails")
        mails = page.locator(".tile[data-id=mail]")
        rows = mails.locator(".ml-row")
        rows.first.wait_for()
        assert rows.count() == 2
        rows.filter(has_text="Noten").click()
        mails.locator(".ml-read").get_by_text("Die Noten sind da.").wait_for()
        assert rows.first.is_hidden(), "one view at a time on the phone"
        page.screenshot(path=str(SHOTS / "mail-phone.png"))
        mails.get_by_role("button", name="Zur Liste").click()
        rows.first.wait_for()

        page.keyboard.press("Alt+0")
        section = page.locator("#mailSection")
        section.get_by_text("muneeb@icloud.com").wait_for()
        assert section.locator("#mailSave").is_hidden(), "accounts are added on the PC"
        assert section.get_by_role("button", name="Entfernen").count() == 0
        assert not errors, errors


def test_calendar_login_problem_shows_without_calendars(orbit, tmp_path, world):
    orbit.fake({"caldav": {"password": "anderes-passwort"}})
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        connect(api, world)
        api("/api/calendars/refresh", {})
        page, errors = pc_page(pw, api)
        open_panel(page, "einstellungen")
        cals = page.locator("#calList")
        cals.get_by_text("iCloud lehnt die Anmeldung ab").wait_for(timeout=5000)
        assert not errors, errors
