"""ORBIT in a real browser: the brain, and a chat that shows its progress."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from talk import say
from test_memory_api import server, wait

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(autouse=True)
def clean(orbit):
    orbit.fake({"reset": True, "loaded": []})
    yield
    orbit.fake({"reset": True, "loaded": []})


@pytest.fixture
def data(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    return folder


@pytest.fixture(params=[(1440, 900), (390, 844)], ids=["pc", "phone"])
def size(request):
    return request.param


def open_page(pw, url, size=(1440, 900), path="/", **context):
    browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page = browser.new_context(viewport={"width": size[0], "height": size[1]}, reduced_motion="reduce", **context).new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("http*://**", lambda r: r.continue_() if r.request.url.startswith(url) else (errors.append(r.request.url), r.abort()))
    page.goto(url + path)
    page.wait_for_function("window.orbitScene")
    return page, errors


def ask(page, text):
    page.get_by_label("Your message").fill(text)
    page.get_by_role("button", name="Ask", exact=True).click()


def ready(page):
    page.get_by_role("button", name="Ask", exact=True).wait_for()


def nav(page, name):
    bar = page.get_by_role("navigation", name="Menu")
    more = bar.get_by_role("button", name="More", exact=True)
    if more.count() and not bar.get_by_role("button", name=name).count():
        more.click()
        bar = page.get_by_role("group", name="More")
    bar.get_by_role("button", name=name).click()


def scene(page):
    return page.evaluate("orbitScene.state()")


def no_overflow(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth && document.documentElement.scrollHeight <= innerHeight")


def test_from_empty_to_the_first_answer(orbit, data, llama, size):
    llama.steer(pieces=["Hello **Muneeb**.\n\n", "<img src=https://evil.test/x.png>\n\n", "```js\nlet a = 1;\n```"], reading=8, pause=0.3)
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        llama.use(api)
        page, errors = open_page(pw, api.url, size)
        page.get_by_role("heading", name="Nothing in here yet").wait_for()
        ask(page, "Hi there, this question is long enough to need two lines on a phone")
        page.wait_for_function(r"/^\d+%$/.test(document.querySelector('.meter strong')?.textContent)")
        page.locator(".meter", has_text=re.compile(r"Reading \d+ of \d+ tokens")).wait_for()
        page.locator(".meter strong", has_text="tokens/s").wait_for()
        page.locator(".answer strong", has_text="Muneeb").wait_for()
        ready(page)
        assert page.locator(".answer pre code").inner_text().strip() == "let a = 1;"
        page.locator(".answer pre button", has_text="Copy").wait_for()
        page.locator(".answer small", has_text="10.0 tokens/s").wait_for()
        assert page.locator(".answer img").count() == 0
        page.wait_for_function("orbitScene.state().notes === 1")
        assert page.get_by_role("heading", name="Nothing in here yet").count() == 0
        no_overflow(page)

        nav(page, "Chat")
        page.locator(".thread .answer").wait_for()
        assert "#/chat/" in page.url
        page.reload()
        page.locator(".thread .mine", has_text="Hi there").wait_for()
        page.locator(".thread .answer small", has_text="Qwen4-35B").wait_for()
        no_overflow(page)
        page.locator(".mine").hover()
        edit = page.locator(".mine button").bounding_box()
        assert edit["x"] + edit["width"] <= size[0] - 16
        assert errors == []


def test_no_percent_when_the_program_reports_none(orbit, tmp_path):
    orbit.fake({"chat_delay": 1.5})
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        page.evaluate("window.seen = []; new MutationObserver(() => { const t = document.querySelector('.meter')?.textContent; if (t) seen.push(t); })"
                      ".observe(document.body, {subtree: true, childList: true, characterData: true})")
        ask(page, "Hello")
        page.locator(".answer .text").wait_for()
        ready(page)
        seen = page.evaluate("seen")
        assert seen and not any("%" in t for t in seen), seen
        assert errors == []


def test_typing_gets_the_model_ready(orbit, data, llama):
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        llama.use(api)
        page, errors = open_page(pw, api.url)
        box = page.get_by_label("Your message")
        box.fill("/think")
        page.wait_for_timeout(300)
        assert not llama.asked(), "a command needs no model"
        with page.expect_response("**/api/chat/warm") as answer:
            box.fill("What")
        assert answer.value.json() == {"warming": True}
        page.wait_for_function("fetch('/api/engine').then(r => r.json()).then(e => e.llama.running)")
        box.fill("What is up?")
        box.press("Enter")
        page.locator(".answer", has_text="What is up?").first.wait_for()
        ready(page)
        assert [a["max_tokens"] == 1 for a in llama.asked()] == [True, False]
        assert not errors


def test_reload_switch_and_stop_during_an_answer(orbit, data, llama, size):
    llama.steer(pieces=[f"word{n} " for n in range(40)], pause=0.15)
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        llama.use(api)
        page, errors = open_page(pw, api.url, size)
        nav(page, "Chat")
        ask(page, "First question")
        page.locator(".answer", has_text="word2 ").wait_for()
        page.reload()
        page.locator(".answer", has_text="word6 ").wait_for()
        assert page.locator(".answer").inner_text().count("word1 ") == 1, "nothing twice after coming back"

        page.locator(".tool", has_text="New").click()
        assert page.locator(".answer").count() == 0
        page.locator(".tool", has_text="Chats").click()
        row = page.locator(".list li", has_text="First question")
        row.locator("small", has_text="answering").wait_for()
        row.locator(".name").click()
        page.locator(".answer", has_text="word12 ").wait_for()

        page.get_by_role("button", name="Stop").click()
        page.get_by_text("You stopped this answer.").wait_for()
        assert "word1 " in page.locator(".answer").inner_text()
        llama.steer(pieces=["done"])
        page.get_by_role("button", name="Try again").click()
        page.locator(".answer", has_text="done").wait_for()
        ready(page)
        assert page.locator(".answer").count() == 1 and page.locator(".mine").count() == 1
        page.go_back()
        page.wait_for_function("document.querySelectorAll('.answer').length === 0")
        assert errors == []


def test_edit_rename_and_delete(orbit, data, llama):
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        llama.use(api)
        page, errors = open_page(pw, api.url)
        nav(page, "Chat")
        for text in ("one", "two", "three"):
            ask(page, text)
            page.locator(".answer", has_text=f"Answer to: {text}").wait_for()
            ready(page)
        mine = page.locator(".mine", has_text="two")
        mine.hover()
        mine.get_by_role("button", name="Edit").click()
        page.get_by_text("Everything after this message will be replaced.").wait_for()
        page.get_by_label("Your message").fill("two, changed")
        page.get_by_role("button", name="Resend").click()
        page.locator(".answer", has_text="Answer to: two, changed").wait_for()
        ready(page)
        assert [t.strip() for t in page.locator(".mine p").all_inner_texts()] == ["one", "two, changed"]

        page.locator(".tool", has_text="Chats").click()
        page.get_by_role("button", name="Rename one").click()
        page.get_by_label("Name of the chat").fill("Numbers")
        page.keyboard.press("Enter")
        page.locator("header h1", has_text="Numbers").wait_for()
        page.get_by_role("button", name="Delete Numbers").click()
        assert api("/api/conversations")[1]["conversations"], "nothing is deleted before the second press"
        page.get_by_role("button", name="Delete", exact=True).click()
        page.get_by_text("No chats yet.").wait_for()
        assert api("/api/conversations")[1]["conversations"] == []
        assert errors == []


def test_the_list_of_chats(orbit, data, size):
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        con = sqlite3.connect(next(data.rglob("orbit.db")))
        now = datetime.now(timezone.utc)
        for key, title, days in (("a", "Maths exam", 0), ("b", "Trip to Munich", 1), ("c", "Maths homework", 400)):
            stamp = (now - timedelta(days=days)).isoformat()
            con.execute("INSERT INTO conversations(id,title,created_at,updated_at) VALUES(?,?,?,?)", (key, title, stamp, stamp))
        con.commit()
        con.close()
        phone = size[0] < 760
        page, errors = open_page(pw, api.url, size, path="/#/chat", **({"has_touch": True, "is_mobile": True} if phone else {}))
        page.locator(".tool", has_text="Chats").click()
        heads = page.locator(".list h2")
        page.get_by_text("Trip to Munich").wait_for()
        assert heads.all_inner_texts()[:2] == ["Today", "Yesterday"] and heads.count() == 3
        page.get_by_label("Search chats").fill("maths")
        page.get_by_text("Trip to Munich").wait_for(state="hidden")
        assert page.locator(".list li").count() == 2
        page.get_by_label("Search chats").fill("maths zebra")
        page.get_by_text("No chat has these words.").wait_for()
        page.get_by_label("Search chats").fill("")
        rename = page.get_by_role("button", name="Rename Trip to Munich")
        if phone:
            assert not rename.is_visible(), "the name has the whole line"
            page.get_by_role("button", name="More for Trip to Munich").click()
        rename.click()
        page.get_by_label("Name of the chat").fill("Trip to Hamburg")
        page.keyboard.press("Enter")
        page.get_by_role("button", name="Trip to Hamburg", exact=True).wait_for()
        no_overflow(page)
        assert not errors


def test_what_was_typed_is_never_lost(orbit, data, llama):
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        llama.use(api)
        page.route("**/api/chat/stream", lambda r: r.fulfill(status=400, json={"detail": "Choose a model first, under Settings."}))
        ask(page, "A long thought")
        page.get_by_role("alert").filter(has_text="Choose a model first").wait_for()
        assert page.get_by_label("Your message").input_value() == "A long thought"
        page.unroute("**/api/chat/stream")
        page.route("**/api/chat/stream", lambda r: r.abort())
        page.get_by_role("button", name="Ask", exact=True).click()
        page.get_by_role("alert").filter(has_text="ORBIT does not answer").wait_for()
        assert page.get_by_label("Your message").input_value() == "A long thought"

        llama.steer(pieces=["Half "], die_after=1)
        page.unroute("**/api/chat/stream")
        page.get_by_role("button", name="Ask", exact=True).click()
        page.locator(".answer .bad").wait_for()
        assert "Half" in page.locator(".answer").inner_text()
        assert errors == []


def test_the_brain_follows_the_content(orbit, data, llama):
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        llama.use(api)
        project = api("/api/plan/projects", {"name": "ReelVault"})[1]["id"]
        for n in range(6):
            api("/api/plan/notes", {"title": f"Note {n}", "body": "a\n\nb", "project_id": project})
        with sqlite3.connect(next(data.rglob("orbit.db"))) as con:
            con.execute("UPDATE plan_notes SET created_at='2026-03-01T10:00:00+00:00' WHERE id<=3")
            con.execute("UPDATE plan_projects SET created_at='2026-02-01T10:00:00+00:00'")
        page, errors = open_page(pw, api.url)
        page.wait_for_function("orbitScene.state().notes === 7")
        small = scene(page)
        assert small["links"] == 6 and page.locator(".time p").inner_text().startswith("7 items, 6 links, 12 messages")
        slider = page.get_by_label("Go back in time")
        slider.fill("500")
        page.locator(".time p", has_text="4 items, 3 links").wait_for()
        assert page.locator(".held button", has_text="Notes").locator("em").inner_text() == "3"
        slider.fill("1000")
        page.locator(".time b", has_text="Today").wait_for()

        page.get_by_role("button", name="Shape: Brain").click()
        for shape in ("Planet", "Ringed planet", "Star", "Galaxy", "Black hole", "DNA", "Tree", "Brain"):
            page.get_by_role("group", name="Shape").get_by_role("button", name=shape, exact=True).click()
            page.wait_for_function("orbitScene.state().morph === 1")
            page.wait_for_timeout(200)
        assert page.evaluate("orbitScene.broken()") == [], "every world has a ground"

        ask(page, "Hello")
        page.wait_for_function("orbitScene.state().notes === 8")
        ready(page)
        page.wait_for_function(f"orbitScene.state().grow > {small['grow']}")
        page.get_by_role("button", name="Close").click()
        chat = next(n["id"] for n in api("/api/brain")[1]["nodes"] if n["group"] == "chats")
        page.wait_for_timeout(600)
        x, y = page.evaluate(f"orbitScene.where({json.dumps(chat)})")
        page.mouse.click(x, y)
        page.get_by_role("button", name="Open chat").click()
        page.locator(".thread .mine", has_text="Hello").wait_for()

        for note in range(1, 7):
            api(f"/api/plan/notes/{note}", method="DELETE")
        page.reload()
        page.wait_for_function("window.orbitScene?.state().notes === 2")
        assert errors == []


def test_used_memories_light_up(orbit, tmp_path):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        say(orbit, api, "Merk dir: Ich trinke gern Tee.", ("remember", {"fact": "Der Nutzer trinkt gern Tee."}), chat="old")
        orbit.fake({"tool_calls": None})
        assert wait(lambda: api("/api/memory")[1]["memories"])
        page, errors = open_page(pw, api.url)
        ask(page, "Was trinke ich gern?")
        ready(page)
        page.locator("details.used summary").click()
        page.locator("details.used li", has_text="Tee").first.wait_for()
        assert scene(page)["used"] >= 1
        page.reload()
        nav(page, "Chat")
        page.locator("details.used").wait_for()
        assert errors == []
