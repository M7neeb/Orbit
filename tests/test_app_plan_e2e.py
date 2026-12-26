"""Calendar, tasks and notes: add, change, finish, delete, come back, and nothing is lost."""
from __future__ import annotations

import datetime as dt
import sqlite3

import pytest
from test_memory_api import server, wait
from test_app_e2e import clean, nav, no_overflow, open_page, size  # noqa: F401

playwright = pytest.importorskip("playwright.sync_api")
TODAY = dt.date.today()


def day(n: int) -> str:
    return (TODAY + dt.timedelta(days=n)).isoformat()


def plan(api, kind):
    return api("/api/plan")[1][kind]


def quick(page, label, text):
    page.get_by_label(label, exact=True).fill(text)
    page.get_by_label(label, exact=True).press("Enter")


def test_tasks_and_projects(orbit, tmp_path, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        nav(page, "Tasks")
        page.get_by_text("Nothing to do yet.").wait_for()
        quick(page, "New task", "Essay <b>draft</b> tomorrow at 3pm")
        page.get_by_role("heading", name="Tomorrow").wait_for()
        row = page.get_by_role("button", name="Change Essay <b>draft</b>")
        assert "15:00" in row.inner_text()
        assert (plan(api, "tasks")[0]["due_date"], plan(api, "tasks")[0]["due_time"]) == (day(1), "15:00")
        assert page.get_by_label("New task", exact=True).input_value() == ""
        no_overflow(page)

        row.click()
        page.get_by_label("Task", exact=True).fill("History essay")
        page.get_by_label("Day", exact=True).fill("")
        page.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="No date").wait_for()
        assert (plan(api, "tasks")[0]["due_date"], plan(api, "tasks")[0]["due_time"]) == (None, None)

        page.get_by_role("button", name="Projects", exact=True).click()
        quick(page, "New project", "Maths")
        page.get_by_role("button", name="Maths 0 to do, 0 notes").click()
        quick(page, "New task", "Learn chapter 4")
        page.get_by_role("button", name="Change Learn chapter 4").wait_for()
        assert page.get_by_text("History essay").count() == 0, "only the picked project"
        page.reload()
        page.get_by_role("button", name="Change Learn chapter 4").wait_for()
        assert page.get_by_text("History essay").count() == 0, "the picked project survives a reload"

        page.get_by_role("checkbox", name="Learn chapter 4").click()
        page.get_by_text("Done: Learn chapter 4").wait_for()
        page.get_by_role("button", name="Undo").click()
        page.get_by_role("checkbox", name="Learn chapter 4", checked=False).click()
        page.get_by_text("All done.").wait_for()
        page.get_by_role("button", name="Done", exact=True).click()
        page.get_by_role("checkbox", name="Learn chapter 4", checked=True).wait_for()
        page.reload()
        page.get_by_role("button", name="Done", exact=True).click()
        page.get_by_role("checkbox", name="Learn chapter 4", checked=True).wait_for()

        page.get_by_label("Project", exact=True).select_option("")
        page.get_by_role("button", name="To do", exact=True).click()
        page.get_by_role("button", name="Change History essay").click()
        page.get_by_role("button", name="Delete History essay").click()
        page.get_by_role("button", name="Keep").click()
        page.get_by_role("button", name="Delete History essay").click()
        page.get_by_role("button", name="Delete", exact=True).click()
        page.get_by_text("All done.").wait_for()
        assert [t["title"] for t in plan(api, "tasks")] == ["Learn chapter 4"]

        page.get_by_role("button", name="Projects", exact=True).click()
        page.get_by_role("button", name="Change Maths").click()
        page.get_by_label("Name", exact=True).fill("Maths exam")
        page.get_by_role("button", name="Save").click()
        page.get_by_role("button", name="Change Maths exam").click()
        page.get_by_role("button", name="Archive", exact=True).click()
        page.get_by_role("heading", name="Archived").wait_for()
        page.get_by_role("button", name="Bring back").click()
        page.get_by_role("heading", name="Archived").wait_for(state="detached")
        page.get_by_role("button", name="Delete Maths exam").click()
        page.get_by_role("button", name="Delete", exact=True).click()
        page.get_by_text("A project keeps its tasks").wait_for()
        assert [t["project_id"] for t in plan(api, "tasks")] == [None], "the tasks of a deleted project stay"
        assert not errors, errors


def test_calendar(orbit, tmp_path, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        api("/api/plan/tasks", {"title": "Hand in essay", "due_date": day(0), "due_time": "18:00"})
        old = (TODAY.replace(day=1) - dt.timedelta(days=70)).replace(day=10)
        api("/api/plan/events", {"title": "Old concert", "date": old.isoformat()})
        page, errors = open_page(pw, api.url, size)
        nav(page, "Calendar")
        page.get_by_text("No appointments.").wait_for()
        quick(page, "New appointment", "Dentist at 9:30")
        entry = page.get_by_role("button", name="Change Dentist")
        assert "09:30" in entry.inner_text()
        no_overflow(page)
        if size[0] > 760:
            month = page.get_by_role("grid", name="Days").bounding_box()
            assert size[1] - 60 < month["y"] + month["height"] <= size[1], "the weeks fill the window"
            assert page.get_by_role("gridcell", selected=True).get_by_text("Dentist").is_visible()

        entry.click()
        page.get_by_label("Place").fill("Cologne")
        page.get_by_label("Reminder").select_option("60")
        page.get_by_role("button", name="Save").click()
        entry.get_by_text("Cologne").wait_for()
        event = next(e for e in plan(api, "events") if e["title"] == "Dentist")
        assert (event["date"], event["time"], event["remind_before"]) == (day(0), "09:30", 60)

        quick(page, "New appointment", "Trip in 2 weeks")
        page.get_by_role("button", name="Change Trip").wait_for()
        assert page.url.endswith(day(14)), "the calendar goes to the day of the new appointment"
        page.reload()
        page.get_by_role("button", name="Change Trip").wait_for()

        page.get_by_role("gridcell", selected=True).focus()
        page.keyboard.press("ArrowUp")
        page.keyboard.press("ArrowUp")
        page.wait_for_function(f"location.hash.endsWith('{day(0)}')")
        # The focus follows on the next frame.
        page.wait_for_function("document.activeElement.getAttribute('aria-current') === 'date'", timeout=5000)

        while old.isoformat()[:7] not in page.url:
            page.get_by_role("button", name="Month before").click()
        page.get_by_role("gridcell", name=f"{old.day} {old:%B}, 1 appointment").click()
        page.get_by_role("button", name="Change Old concert").wait_for()

        page.get_by_role("button", name="Today", exact=True).click()
        page.get_by_role("button", name="Change Dentist").click()
        page.get_by_role("button", name="Delete Dentist").click()
        page.get_by_role("button", name="Delete", exact=True).click()
        page.get_by_text("No appointments.").wait_for()
        page.get_by_role("button", name="18:00 Hand in essay").click()
        assert page.get_by_label("Task", exact=True).input_value() == "Hand in essay"
        assert not errors, errors


def test_the_week(orbit, tmp_path, size):  # noqa: F811
    wide = size[0] > 760
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        monday = TODAY - dt.timedelta(days=TODAY.weekday())
        first, later = monday.isoformat(), (monday + dt.timedelta(days=8)).isoformat()
        for title, date, time in (("Maths", first, "08:00"), ("Physics", first, "08:30"), ("Holiday", first, None), ("Football", later, "18:00")):
            api("/api/plan/events", {"title": title, "date": date, "time": time})
        api("/api/plan/tasks", {"title": "Hand in essay", "due_date": first})
        page, errors = open_page(pw, api.url, size)
        nav(page, "Calendar")
        page.get_by_role("button", name="Week", exact=True).click()
        week = page.locator(".week").first
        for title in ("Maths", "Physics", "Holiday", "Hand in essay"):
            week.get_by_role("button", name=title).wait_for()
        assert week.get_by_text("Football").count() == 0
        no_overflow(page)
        if wide:
            a, b = (week.get_by_role("button", name=t).bounding_box() for t in ("Maths", "Physics"))
            assert a["x"] + a["width"] <= b["x"] + 1 and a["y"] < b["y"], "side by side, the later one lower"

        page.get_by_role("button", name="Week after").click()
        week.get_by_role("button", name="Football").wait_for()
        page.reload()
        week.get_by_role("button", name="Football").wait_for()
        assert page.get_by_role("button", name="Week", exact=True).get_attribute("aria-pressed") == "true", "it comes back the way it was left"

        week.get_by_role("button", name="Football").click()
        assert page.get_by_label("Title", exact=True).input_value() == "Football"
        assert page.url.endswith(later)
        page.get_by_role("button", name="Cancel").click()

        if wide:
            # An empty hour of the next day. On a slow PC the next picture takes a while, and nothing typed may get lost.
            page.evaluate("() => { const draw = requestAnimationFrame; window.requestAnimationFrame = f => setTimeout(() => draw(f), 1500); }")
            week.locator(".day").nth(2).click(position={"x": 20, "y": 5})
            box = page.get_by_label("New appointment", exact=True)
            hour = box.input_value().strip().removeprefix("at ")
            assert box.evaluate("el => el === document.activeElement && el.selectionStart === 0")
            assert page.get_by_role("button", name="Add", exact=True).is_disabled(), "it has no name yet"
            page.keyboard.type("Dentist")
            page.keyboard.press("Enter")
            week.get_by_role("button", name="Dentist").wait_for()
            made = next(e for e in plan(api, "events") if e["title"] == "Dentist")
            assert (made["date"], made["time"]) == ((monday + dt.timedelta(days=9)).isoformat(), hour)

        page.get_by_role("button", name="Month", exact=True).click()
        page.get_by_role("grid", name="Days").wait_for()
        page.get_by_role("button", name="Today", exact=True).click()
        assert errors == []


def test_notes(orbit, tmp_path, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        nav(page, "Notes")
        page.get_by_text("No notes yet.").wait_for()
        page.get_by_role("button", name="New note").click()
        page.get_by_label("Title").fill("Shopping")
        box = page.get_by_label("Note", exact=True)
        box.press_sequentially("Milk, bread", delay=20)
        page.get_by_text("Saved", exact=True).wait_for()
        assert box.evaluate("el => el === document.activeElement"), "saving does not interrupt the typing"
        box.press_sequentially(" and eggs", delay=20)
        assert wait(lambda: plan(api, "notes")[0]["body"] == "Milk, bread and eggs")
        assert len(plan(api, "notes")) == 1
        no_overflow(page)
        page.reload()
        page.wait_for_function("document.querySelector('textarea')?.value === 'Milk, bread and eggs'")

        # Leaving a saved note, and leaving one in the middle of a word.
        nav(page, "Tasks")
        page.get_by_text("Nothing to do yet.").wait_for()
        nav(page, "Notes")
        page.get_by_role("button", name="New note").click()
        box.fill("Second note")
        nav(page, "Calendar")
        assert wait(lambda: len(plan(api, "notes")) == 2)
        nav(page, "Notes")
        page.get_by_label("Search notes").fill("milk")
        page.locator("li", has_text="Second note").wait_for(state="detached")
        page.locator("li button", has_text="Shopping").click()
        page.wait_for_function("document.querySelector('textarea')?.value === 'Milk, bread and eggs'")

        page.get_by_role("button", name="Delete this note").click()
        page.get_by_role("button", name="Delete", exact=True).click()
        page.get_by_text("No note has these words.").wait_for()
        assert [n["body"] for n in plan(api, "notes")] == ["Second note"]
        assert not errors, errors


def test_a_note_with_a_checklist(orbit, tmp_path, size):  # noqa: F811
    def body():
        return next((n["body"] for n in plan(api, "notes")), "")

    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        nav(page, "Notes")
        page.get_by_role("button", name="New note").click()
        box = page.get_by_label("Note", exact=True)
        box.press_sequentially("To pack")
        page.get_by_role("button", name="Heading").click()
        box.press("End")
        box.press("Enter")
        page.get_by_role("button", name="Checklist").click()
        for word in ("Charger", "Passport"):
            box.press_sequentially(word)
            box.press("Enter")
        box.press("Enter")
        box.press_sequentially("See ")
        box.press("Control+b")
        box.press_sequentially("you")
        text = "## To pack\n- [ ] Charger\n- [ ] Passport\n\nSee **you**"
        assert box.input_value() == text
        box.press("Control+z")
        assert box.input_value() != text, "typing can be taken back"
        box.press("Control+Shift+z")
        assert box.input_value() == text
        assert wait(lambda: body() == text)

        page.get_by_role("button", name="Read", exact=True).click()
        page.get_by_role("heading", name="To pack").wait_for()
        first = page.get_by_role("checkbox", name="Charger")
        first.click()
        assert wait(lambda: body() == text.replace("[ ] Charger", "[x] Charger"))
        assert first.is_checked() and first.evaluate("el => el === document.activeElement"), "the keyboard stays on the box"
        page.locator("li", has_text="Passport").last.click()
        assert wait(lambda: "[x] Passport" in body()), "the words tick it too"
        first.press("Space")
        assert wait(lambda: "[ ] Charger" in body())
        no_overflow(page)

        page.reload()
        page.get_by_role("checkbox", name="Passport").wait_for()
        assert page.get_by_role("checkbox", name="Passport").is_checked()
        assert box.count() == 0, "a note with a shape opens to be read"
        page.locator(".read strong").click()
        assert box.evaluate("el => el === document.activeElement"), "a click into the text goes on writing"
        nav(page, "Notes")
        page.locator("li small", has_text="1 of 2 done").wait_for()
        assert page.locator(".list li b").inner_text() == "To pack"
        assert not errors, errors


def test_a_note_that_cannot_be_saved_is_kept(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        nav(page, "Notes")
        page.route("**/api/plan/notes", lambda r: r.abort())
        page.get_by_role("button", name="New note").click()
        box = page.get_by_label("Note", exact=True)
        box.fill("Precious")
        page.get_by_text("Not saved", exact=True).wait_for()
        nav(page, "Tasks")
        nav(page, "Notes")
        assert box.input_value() == "Precious"
        page.unroute("**/api/plan/notes")
        page.get_by_role("button", name="Try again").click()
        page.get_by_text("Saved", exact=True).wait_for()
        assert [n["body"] for n in plan(api, "notes")] == ["Precious"]
        assert not errors, errors


def test_the_page_follows_other_devices(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        note = api("/api/plan/notes", {"title": "Plan", "body": "one"})[1]["id"]
        page, errors = open_page(pw, api.url)
        page.goto(f"{api.url}/#/notes/{note}")
        box = page.get_by_label("Note", exact=True)
        page.wait_for_function("document.querySelector('textarea')?.value === 'one'")
        api(f"/api/plan/notes/{note}", {"body": "two"}, method="PUT")
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        page.wait_for_function("document.querySelector('textarea')?.value === 'two'")
        api(f"/api/plan/notes/{note}", method="DELETE")
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        page.get_by_text("That note does not exist any more.").wait_for()
        assert box.count() == 0
        assert not errors, errors


def test_dots_open_what_they_stand_for(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        project = api("/api/plan/projects", {"name": "Maths"})[1]["id"]
        note = api("/api/plan/notes", {"title": "Formulas", "body": "a"})[1]["id"]
        task = api("/api/plan/tasks", {"title": "Learn", "project_id": project})[1]["id"]
        event = api("/api/plan/events", {"title": "Exam", "date": day(3)})[1]["id"]
        page, errors = open_page(pw, api.url)
        for dot, button, there in ((f"notes:{note}", "Open note", page.get_by_label("Title")), (f"plans:t{task}", "Open task", page.get_by_label("Task", exact=True)),
                                   (f"plans:e{event}", "Open appointment", page.get_by_role("button", name="Change Exam")),
                                   (f"projects:{project}", "Show its tasks", page.get_by_role("button", name="Change Learn"))):
            nav(page, "Brain")
            page.wait_for_function("orbitScene.state().notes === 4")
            page.evaluate("id => orbitScene.pick(id)", dot)  # turns the brain, as dots at the back cannot be tapped
            page.wait_for_timeout(1200)
            page.mouse.click(*page.evaluate("id => orbitScene.where(id)", dot))
            page.get_by_role("button", name=button).click()
            there.wait_for()
        assert not errors, errors


def test_outside_appointments(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        api("/api/plan/events", {"title": "Mine", "date": day(0)})
        with sqlite3.connect(next(tmp_path.rglob("orbit.db"))) as con:
            con.execute("UPDATE plan_events SET title='Lesson', calendar='untis', status='cancelled'")
        con.close()
        page, errors = open_page(pw, api.url)
        nav(page, "Calendar")
        page.get_by_text("Cancelled", exact=True).wait_for()
        assert page.get_by_role("button", name="Change Lesson").count() == 0, "ORBIT only changes what it may"
        assert not errors, errors


def test_older_months_are_fetched_once(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        nav(page, "Calendar")
        for _ in range(3):
            page.get_by_role("button", name="Month before").click()
        page.wait_for_timeout(500)
        asked: list[str] = []
        page.on("request", lambda r: asked.append(r.url) if "/api/plan" in r.url else None)
        page.wait_for_timeout(1500)
        assert len(asked) <= 1, "the open month does not ask again and again"
        assert not errors, errors


def test_typing_while_the_note_before_is_saved(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        one, two = (api("/api/plan/notes", {"title": t, "body": t})[1]["id"] for t in ("One", "Two"))
        page, errors = open_page(pw, api.url)
        page.goto(f"{api.url}/#/notes/{one}")
        box = page.get_by_label("Note", exact=True)
        page.wait_for_function("document.querySelector('textarea')?.value === 'One'")
        page.evaluate("""() => { const real = fetch; window.fetch = async (path, o) => {
            if (o?.method === 'PUT') await new Promise(r => setTimeout(r, 700)); return real(path, o); }; }""")
        box.press_sequentially(" first")
        page.locator("li button", has_text="Two").click()
        box.press_sequentially(" second")
        page.wait_for_function("document.querySelector('textarea')?.value === 'Two'")
        bodies = {n["id"]: n["body"] for n in plan(api, "notes")}
        assert bodies == {one: "One first second", two: "Two"}

        page.get_by_role("button", name="Delete this note").click()
        page.locator("li button", has_text="One").click()
        page.wait_for_function("document.querySelector('textarea')?.value.startsWith('One')")
        assert page.get_by_text("Delete for good?").count() == 0, "the question was about the other note"

        page.get_by_label("Title").fill("One ")
        page.get_by_text("Saved", exact=True).wait_for()
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        page.wait_for_timeout(500)
        assert page.get_by_label("Title").input_value() == "One ", "a space at the end stays while the title goes on"
        assert not errors, errors


def test_the_same_note_changed_on_two_devices(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        note = api("/api/plan/notes", {"title": "Plan", "body": "old"})[1]["id"]
        page, errors = open_page(pw, api.url)
        page.goto(f"{api.url}/#/notes/{note}")
        page.wait_for_function("document.querySelector('textarea')?.value === 'old'")
        api(f"/api/plan/notes/{note}", {"body": "from the phone"}, method="PUT")
        page.get_by_label("Note", exact=True).fill("from the PC")
        page.get_by_text("is now a note of its own").wait_for()
        assert wait(lambda: len(plan(api, "notes")) == 2)
        assert {n["body"] for n in plan(api, "notes")} == {"from the phone", "from the PC"}
        assert not errors, errors


def test_text_survives_a_reload_and_a_failed_delete(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        note = api("/api/plan/notes", {"title": "Plan", "body": "old"})[1]["id"]
        page, errors = open_page(pw, api.url)
        page.goto(f"{api.url}/#/notes/{note}")
        page.wait_for_function("document.querySelector('textarea')?.value === 'old'")
        page.route("**/api/plan/notes/*", lambda r: r.abort())
        page.get_by_label("Note", exact=True).fill("new")
        page.get_by_role("button", name="Delete this note").click()
        page.get_by_role("button", name="Delete", exact=True).click()
        page.get_by_text("Not saved", exact=True).wait_for()
        assert page.get_by_label("Note", exact=True).input_value() == "new"
        page.unroute("**/api/plan/notes/*")
        page.reload()
        assert wait(lambda: plan(api, "notes")[0]["body"] == "new")
        assert len(plan(api, "notes")) == 1
        page.wait_for_function("localStorage.getItem('orbit.note.unsaved') === null")
        assert not errors, errors


def test_the_next_task_can_be_typed_at_once(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        nav(page, "Tasks")
        page.evaluate("""() => { const real = fetch; window.fetch = async (path, o) => {
            if (o?.method === 'POST') await new Promise(r => setTimeout(r, 600)); return real(path, o); }; }""")
        quick(page, "New task", "First")
        page.get_by_label("New task", exact=True).fill("Second")
        page.get_by_role("button", name="Change First").click()
        assert page.get_by_label("New task", exact=True).input_value() == "Second"
        page.reload()
        assert page.get_by_label("Task", exact=True).input_value() == "First", "an open task is still open after a reload"
        page.get_by_role("button", name="Cancel").click()
        page.get_by_role("button", name="Change First").wait_for()
        assert not errors, errors


def test_two_notes_with_the_same_text_stay_two(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        api("/api/plan/notes", {"title": "Same", "body": "text"})
        page, errors = open_page(pw, api.url)
        nav(page, "Notes")
        page.get_by_role("button", name="New note").click()
        page.get_by_label("Title").fill("Same")
        page.get_by_label("Note", exact=True).fill("text")
        page.get_by_text("Saved", exact=True).wait_for()
        page.get_by_label("Note", exact=True).fill("text and more")
        assert wait(lambda: plan(api, "notes")[0]["body"] == "text and more")
        assert sorted(n["body"] for n in plan(api, "notes")) == ["text", "text and more"]
        assert not errors, errors


def test_a_new_note_is_made_once_when_the_answer_gets_lost(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        nav(page, "Notes")
        page.route("**/api/plan/notes", lambda r: (r.fetch(), r.abort()))
        page.get_by_role("button", name="New note").click()
        page.get_by_label("Note", exact=True).fill("Once")
        page.get_by_text("Not saved", exact=True).wait_for()
        page.unroute("**/api/plan/notes")
        page.get_by_label("Note", exact=True).fill("Once only")
        assert wait(lambda: plan(api, "notes")[0]["body"] == "Once only")
        assert len(plan(api, "notes")) == 1 and page.get_by_label("Title").input_value() == ""
        assert not errors, errors


def test_a_changed_field_elsewhere_is_taken_over(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        note = api("/api/plan/notes", {"title": "Old", "body": "old"})[1]["id"]
        page, errors = open_page(pw, api.url)
        page.goto(f"{api.url}/#/notes/{note}")
        page.wait_for_function("document.querySelector('textarea')?.value === 'old'")
        api(f"/api/plan/notes/{note}", {"title": "New", "body": "from the phone"}, method="PUT")
        page.get_by_label("Title").fill("New")
        page.wait_for_function("document.querySelector('textarea')?.value === 'from the phone'")
        assert not errors, errors


def test_an_open_task_keeps_its_text_when_another_is_ticked(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        for title in ("First", "Second"):
            api("/api/plan/tasks", {"title": title})
        page, errors = open_page(pw, api.url)
        nav(page, "Tasks")
        page.get_by_role("button", name="Change First").click()
        page.get_by_label("Task", exact=True).fill("First, but longer")
        page.get_by_role("checkbox", name="Second").click()
        page.get_by_text("Done: Second").wait_for()
        assert page.get_by_label("Task", exact=True).input_value() == "First, but longer"
        assert not errors, errors


def test_what_belongs_nowhere_and_what_comes_later(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        project = api("/api/plan/projects", {"name": "Maths"})[1]["id"]
        api("/api/plan/tasks", {"title": "In a project", "project_id": project})
        loose = api("/api/plan/tasks", {"title": "On its own"})[1]["id"]
        for n in range(1, 8):
            api("/api/plan/events", {"title": f"Meeting {n}", "date": day(n), "place": "Cologne"})
        with sqlite3.connect(next(tmp_path.rglob("orbit.db"))) as con:
            con.execute("UPDATE plan_tasks SET remind_at=? WHERE id=?", (day(1) + "T17:30:00", loose))
        con.close()
        page, errors = open_page(pw, api.url, path="/#/tasks")
        page.get_by_label("Project", exact=True).select_option("0")
        page.get_by_role("button", name="Change In a project").wait_for(state="detached")
        page.reload()
        entry = page.get_by_role("button", name="Change On its own")
        assert "reminder tomorrow, 17:30" in entry.inner_text()
        assert page.get_by_role("button", name="Change In a project").count() == 0
        quick(page, "New task", "Also on its own")
        page.get_by_role("button", name="Change Also on its own").wait_for()
        assert next(t for t in plan(api, "tasks") if t["title"] == "Also on its own")["project_id"] is None

        nav(page, "Calendar")
        page.get_by_role("button", name="Meeting 5").wait_for()
        assert page.get_by_role("button", name="Meeting 6").count() == 0
        page.get_by_role("button", name="Show more").click()
        page.get_by_role("button", name="Meeting 7").wait_for()
        assert not errors, errors


def test_the_start_shows_the_day(orbit, tmp_path, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        mine = page.get_by_role("region", name="Your day")
        mine.get_by_text("Nothing left for today.").wait_for()
        no_overflow(page)

        api("/api/plan/events", {"title": "Trip to Munich", "date": day(3), "time": "06:12"})
        api("/api/plan/events", {"title": "Holiday", "date": day(20)})
        page.reload()
        mine.get_by_role("button", name="Trip to Munich").wait_for()
        assert mine.get_by_text("Holiday").count() == 0, "only the next one"

        api("/api/plan/events", {"title": "Christmas market", "date": day(0), "place": "Cologne"})
        api("/api/plan/tasks", {"title": "Send the form", "due_date": day(-2)})
        for n in range(6):
            api("/api/plan/tasks", {"title": f"Task {n}", "due_date": day(0)})
        with sqlite3.connect(next(tmp_path.rglob("orbit.db"))) as con:
            now = dt.datetime.now(dt.timezone.utc)
            for uid, seen, bulk, date in ((1, 0, 0, now), (2, 1, 0, now), (3, 0, 1, now), (4, 0, 0, now - dt.timedelta(days=30))):
                con.execute("INSERT INTO mail_messages(account,uid,from_name,subject,date,seen,bulk) VALUES('a',?,'Lisa','Hi',?,?,?)", (uid, date.isoformat(), seen, bulk))
        page.reload()
        mine.get_by_role("button", name="Christmas market").wait_for()
        assert mine.get_by_text("Trip to Munich").count() == 0, "today is not empty any more"
        assert mine.get_by_role("checkbox").count() == 4
        mine.get_by_role("button", name="3 more tasks").wait_for()
        mine.get_by_role("button", name="1 new mail", exact=True).wait_for()
        no_overflow(page)

        mine.get_by_role("checkbox", name="Send the form").click()
        mine.get_by_text("Done: Send the form").wait_for()
        assert [t["title"] for t in plan(api, "tasks") if t["done_at"]] == ["Send the form"]
        mine.get_by_role("button", name="Undo").click()
        mine.get_by_role("checkbox", name="Send the form").wait_for()
        assert not [t for t in plan(api, "tasks") if t["done_at"]]

        mine.get_by_role("button", name="Christmas market").click()
        page.get_by_role("heading", name="Calendar").wait_for()
        page.go_back()
        mine.get_by_role("button", name="Send the form").click()
        page.get_by_label("Task", exact=True).wait_for()
        assert errors == []
