"""Termine, Aufgaben and Notizen in a real browser: add, edit, finish, delete, and everything stays after a reload."""
from __future__ import annotations

import datetime as dt

import pytest
from test_memory_api import server

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(autouse=True)
def clean(orbit):
    orbit.fake({"reset": True, "loaded": []})
    yield
    orbit.fake({"reset": True, "loaded": []})


def open_page(pw, url, width=1440, height=900):
    page = pw.chromium.launch().new_page(viewport={"width": width, "height": height})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("http*://**", lambda r: r.continue_() if r.request.url.startswith(url) else r.abort())
    page.goto(url)
    page.wait_for_selector("#nav .nav")
    return page, errors


def test_tasks_and_projects_panel(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        page.keyboard.press("Alt+3")
        tile = page.locator(".tile[data-id=aufgaben]")
        tile.get_by_text("Noch keine Aufgaben").wait_for()
        quick = tile.locator("#tkQuick")
        quick.fill("Referat <b>fertig</b> morgen um 15 Uhr")
        quick.press("Enter")
        row = tile.locator("li.task", has_text="Referat")
        row.wait_for()
        assert row.locator("span").first.inner_text() == "Referat <b>fertig</b>", "typed text is shown as text"
        assert tile.locator("h4", has_text="Morgen").count() == 1
        assert "morgen, 15:00" in row.locator(".meta").inner_text()

        row.locator(".t").click()
        form = tile.locator("[data-tform]")
        form.locator("input[name=title]").fill("Referat Geschichte")
        form.locator("input[name=date]").fill("")
        form.get_by_role("button", name="Speichern").click()
        tile.locator("h4", has_text="Ohne Datum").wait_for()

        tile.get_by_role("button", name="Projekte").click()
        new = tile.locator("[data-pnew] input")
        new.fill("Mathe")
        new.press("Enter")
        page.wait_for_function("document.querySelector('#tkFilter').selectedOptions[0].textContent.startsWith('Mathe')")
        quick = tile.locator("#tkQuick")
        quick.fill("Kapitel 4 lernen")
        quick.press("Enter")
        tile.locator("li.task", has_text="Kapitel 4").wait_for()
        assert tile.locator("li.task", has_text="Referat").count() == 0, "the filter shows only Mathe"

        tile.locator("li.task", has_text="Kapitel 4").locator(".chk").check()
        tile.get_by_text("Alles erledigt.").wait_for()
        page.reload()
        page.wait_for_selector("#tkFilter")
        tasks = {t["title"]: t for t in api("/api/plan")[1]["tasks"]}
        mathe = api("/api/plan")[1]["projects"][0]
        assert tasks["Kapitel 4 lernen"]["done_at"] and tasks["Kapitel 4 lernen"]["project_id"] == mathe["id"]
        assert tasks["Referat Geschichte"]["due_date"] is None
        tile = page.locator(".tile[data-id=aufgaben]")
        tile.locator("#tkFilter").select_option(str(mathe["id"]))
        tile.get_by_role("button", name="Erledigt (1)").click()
        assert tile.locator("li.task.done", has_text="Kapitel 4").count() == 1

        tile.locator("#tkFilter").select_option("all")
        tile.locator("li.task", has_text="Referat").locator(".t").click()
        delete = tile.locator("[data-tdel]")
        delete.click()
        assert delete.inner_text() == "Wirklich löschen?"
        delete.click()
        tile.locator("li.task", has_text="Referat").wait_for(state="detached")
        assert not errors, errors


def test_calendar_panel_and_old_browser_data(orbit, tmp_path):
    today = dt.date.today().isoformat()
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        page.evaluate("""() => {
            localStorage.setItem('orbit.appts.v1', JSON.stringify([{id: 1, t: 'Team-Check-in', d: '2030-05-01', h: '09:30', p: 'Köln'},
                {id: 1733000000000, t: 'Messe', d: '2030-05-01', h: '10:00', p: 'München'}]));
            localStorage.setItem('orbit.tasks', JSON.stringify([{t: 'Projektidee skizzieren', d: false}, {t: 'Steuer machen', d: true}]));
        }""")
        page.reload()
        page.wait_for_function("localStorage.getItem('orbit.appts.v1') === null && localStorage.getItem('orbit.tasks') === null")
        assert [e["title"] for e in api("/api/plan")[1]["events"]] == ["Messe"], "the old examples stay out"
        assert [t["title"] for t in api("/api/plan")[1]["tasks"]] == ["Steuer machen"]

        page.keyboard.press("Alt+2")
        tile = page.locator(".tile[data-id=kalender]")
        tile.locator(".ap", has_text="Messe").wait_for()
        tile.locator(f"[data-day='{today}']").click()
        tile.get_by_text("Keine Termine an diesem Tag.").wait_for()
        quick = tile.locator("#evQuick")
        quick.fill("Arzt 9 Uhr")
        quick.press("Enter")
        entry = tile.locator(".ap", has_text="Arzt")
        entry.wait_for()
        assert entry.locator(".time").inner_text() == "09:00"
        assert tile.locator(f"[data-day='{today}'].e").count() == 1

        entry.click()
        form = tile.locator("[data-evform]")
        form.locator("input[name=place]").fill("Köln")
        form.locator("select[name=lead]").select_option("60")
        form.get_by_role("button", name="Speichern").click()
        tile.locator(".ap", has_text="Köln, Deutschland").wait_for()
        event = next(e for e in api("/api/plan")[1]["events"] if e["title"] == "Arzt")
        assert (event["date"], event["place"], event["remind_before"]) == (today, "Köln", 60)

        page.reload()
        page.wait_for_selector(".tile[data-id=kalender] .ap")
        tile = page.locator(".tile[data-id=kalender]")
        tile.locator(".ap", has_text="Arzt").click()
        tile.locator("[data-evdel]").click()
        tile.locator("[data-evdel]").click()
        tile.locator(".ap", has_text="Arzt").wait_for(state="detached")
        assert [e["title"] for e in api("/api/plan")[1]["events"]] == ["Messe"]
        assert not errors, errors


def to_list(tile):
    if tile.locator("[data-back]").is_visible():  # narrow panel: list and editor take turns
        tile.locator("[data-back]").click()


def test_notes_panel(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        page.keyboard.press("Alt+4")
        tile = page.locator(".tile[data-id=notizen]")
        tile.get_by_role("button", name="Neu").click()
        tile.locator("#noteTitle").wait_for()
        tile.locator("#noteTitle").fill("Einkauf")
        tile.locator("#noteBody").press_sequentially("Milch, Brot", delay=20)
        tile.get_by_text("Gespeichert", exact=True).wait_for()
        assert tile.locator("#noteBody").evaluate("el => el === document.activeElement"), "typing is not interrupted"
        to_list(tile)
        assert tile.locator(".nitem", has_text="Einkauf").inner_text().startswith("Einkauf")

        tile.get_by_role("button", name="Neu").click()
        tile.locator("#noteBody").fill("Zweite Notiz")
        page.wait_for_timeout(900)
        to_list(tile)
        tile.locator("#noteSearch").fill("milch")
        assert tile.locator(".nitem").count() == 1

        page.reload()
        tile = page.locator(".tile[data-id=notizen]")
        tile.locator(".nitem", has_text="Einkauf").click()
        assert tile.locator("#noteBody").input_value() == "Milch, Brot"
        tile.locator("[data-notedel]").click()
        tile.locator("[data-notedel]").click()
        tile.locator(".nitem", has_text="Einkauf").wait_for(state="detached")
        assert [n["body"] for n in api("/api/plan")[1]["notes"]] == ["Zweite Notiz"]
        assert not errors, errors


def test_chat_updates_open_panels_and_reminder_settings(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        page.keyboard.press("Alt+1")
        page.keyboard.press("Alt+3")
        page.keyboard.press("Alt+4")
        page.wait_for_selector("#orbitChatInput")
        page.fill("#orbitChatInput", "Notiz für Projekt Mathe: Kapitel 4 wiederholen")
        page.click("#orbitChatSend")
        page.locator(".tile[data-id=notizen] .nitem", has_text="Kapitel 4").wait_for()
        page.fill("#orbitChatInput", "Aufgabe: Milch kaufen morgen")
        page.click("#orbitChatSend")
        page.locator(".tile[data-id=aufgaben] li.task", has_text="Milch kaufen").wait_for()
        assert "Mathe" in page.locator("#tkFilter").inner_text(), "a project made in the chat shows up in the filter"

        page.keyboard.press("Alt+0")
        page.wait_for_selector("#remMorning")
        page.wait_for_function("document.querySelector('#remMorning').value === '08:00'")
        page.fill("#remMorning", "07:30")
        page.select_option("#remLead", "30")
        page.click("#remSave")
        page.locator("#remInfo").get_by_text("Gespeichert.", exact=True).wait_for()
        page.reload()
        page.wait_for_function("document.querySelector('#remMorning')?.value === '07:30'")
        assert page.input_value("#remLead") == "30"
        assert api("/api/settings/reminders")[1] == {"enabled": True, "morning": "07:30", "event_lead_min": 30}
        assert not errors, errors
