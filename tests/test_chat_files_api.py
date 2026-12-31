"""Photos and files in a message, the internet for one chat, and working on a project."""
from __future__ import annotations

import base64
import datetime as dt
import json
import subprocess
import urllib.request

import pytest
from test_app_e2e import open_page, playwright, ready, size  # noqa: F401
from test_brains_api import connect
from test_chat_stream import ask, history, text
from test_desk_api import yes
from test_memory_api import server
from test_pc_api import calls, clean, data  # noqa: F401
from test_phone_api import PHONE, pair
from test_phone_api import ask as raw
from test_tools_api import asks, results, steps, table, use

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEElEQVR4nGP4z8AARAwQCgAf7gP9i18U1AAAAABJRU5ErkJggg==")


def send(api, name, content):
    request = urllib.request.Request(f"{api.url}/api/chat/files?name={urllib.request.quote(name)}", content, {"Content-Type": "application/octet-stream"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def last(llama):
    return llama.asked()[-1]["messages"][-1]


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "game"
    folder.mkdir()
    (folder / "player.py").write_text("def jump():\n    return 3\n", encoding="utf-8")
    subprocess.run("git init -q -b work && git add . && git -c user.name=a -c user.email=a@b.c commit -qm one", cwd=folder, shell=True, check=True)
    return folder


def test_a_file_goes_with_the_message_and_with_the_chat(orbit, data, llama):  # noqa: F811
    with server(orbit, data) as api:
        llama.use(api)
        status, file = send(api, "C:\\secret\\plan.md", b"# Trip\nWe meet at the harbour.")
        assert (status, file["name"], file["kind"]) == (200, "plan.md", "text")
        ask(api, "Where do we meet?", files=[file["id"]])
        assert '<file name="plan.md">\n# Trip\nWe meet at the harbour.\n</file>' in last(llama)["content"]
        ask(api, "And then?")
        assert "harbour" in str(llama.asked()[-1]["messages"][:-1]), "the file stays in the chat"
        shown = history(api)["messages"][0]
        assert shown["content"] == "Where do we meet?" and shown["files"] == [file]
        api("/api/conversations/main", method="DELETE")
        assert table(data, "SELECT COUNT(*) FROM chat_files") == [(0,)] and not list((data / "Chats_und_Gedaechtnis" / "Files").iterdir())


def test_a_picture_is_shown_to_a_model_that_can_see(orbit, data, llama):  # noqa: F811
    with server(orbit, data) as api:
        llama.use(api)
        photo = send(api, "cat.png", PNG)[1]
        ask(api, "", files=[photo["id"]])
        assert isinstance(last(llama)["content"], str) and "You cannot see this picture" in last(llama)["content"], "without its second file this model is blind"
        eyes = llama.model.parent / "mmproj-model.gguf"
        eyes.write_bytes(b"GGUF")
        try:
            ask(api, "What is this?", "two", files=[send(api, "cat.png", PNG)[1]["id"]])
            words, picture = last(llama)["content"]
            assert "What is this?" in words["text"] and picture["image_url"]["url"] == "data:image/png;base64," + base64.b64encode(PNG).decode()
            for n in range(5):
                ask(api, f"And number {n}?", "two", files=[send(api, f"{n}.png", PNG)[1]["id"]])
            sent = [p for m in llama.asked()[-1]["messages"] if isinstance(m["content"], list) for p in m["content"] if p["type"] == "image_url"]
            assert len(sent) == 4 and "not shown again: cat.png" in str(llama.asked()[-1]["messages"])
        finally:
            eyes.unlink()
        got = urllib.request.urlopen(f"{api.url}/api/chat/files/{photo['id']}", timeout=10)
        assert got.read() == PNG and got.headers["X-Content-Type-Options"] == "nosniff"


def test_what_cannot_be_sent(orbit, data, llama):  # noqa: F811
    with server(orbit, data) as api:
        llama.use(api)
        assert send(api, "a.zip", b"PK\x03\x04\0\0\0")[0] == 415 and send(api, "a.txt", b"")[0] == 400
        assert send(api, "page.png", b"<script>alert(1)</script>")[1]["kind"] == "text", "what a file is says its content, not its name"
        file = send(api, "a.txt", b"one")[1]
        assert api("/api/chat/stream", {"message": "", "files": []})[0] == 400
        assert api("/api/chat/stream", {"message": "Hi", "files": ["nothing"]})[0] == 400
        ask(api, "Hi", files=[file["id"]])
        assert api("/api/chat/stream", {"message": "Hi", "files": [file["id"]], "conversation_id": "other"})[0] == 400, "a file belongs to one message"
        question = history(api)["messages"][0]
        ask(api, "Hello", files=[file["id"]], edit_of=question["id"])
        assert [m.get("files") for m in history(api)["messages"]] == [[file], None], "a changed message keeps its file"
        spare = send(api, "b.txt", b"two")[1]
        assert api(f"/api/chat/files/{spare['id']}", method="DELETE")[0] == 200 and api(f"/api/chat/files/{file['id']}", method="DELETE")[0] == 200
        assert table(data, "SELECT name FROM chat_files") == [("page.png",), ("a.txt",)], "what was sent goes only with its message"


def test_the_internet_is_a_choice_of_each_chat(orbit, data, llama):  # noqa: F811
    def tools():
        return {t["function"]["name"] for t in llama.asked()[-1]["tools"]}
    with server(orbit, data) as api:
        llama.use(api)
        ask(api, "Hi")
        assert {"web_search", "web_read", "weather_now"} <= tools() and history(api)["web"] is True
        assert api("/api/chat/web", {"conversation_id": "main", "on": False})[1] == {"web": False}
        use(llama, ("web_search", {"words": "secret"}))
        assert steps(ask(api, "Look it up"))[0]["state"] == "failed"
        assert not {"web_search", "web_read", "weather_now"} & tools() and "switched it off for this chat" in str(llama.asked()[-1]["messages"])
        ask(api, "Hi", "new", web=False)
        assert history(api, "new")["web"] is False
        assert api("/api/chat/web", {"conversation_id": "nope", "on": True})[0] == 404
    with server(orbit, data) as api:
        assert history(api)["web"] is False, "it is still off after a restart"
        ask(api, "Hi", "other")
        assert history(api, "other")["web"] is True


def test_working_on_a_project(orbit, data, llama, calls, repo):  # noqa: F811
    code = repo / "player.py"
    with server(orbit, data) as api:
        llama.use(api)
        game = connect(api, repo)
        change = ("pc_file_edit", {"path": "player.py", "old": "return 3", "new": "return 4"})
        use(llama, change)
        assert steps(ask(api, "Jump higher", project=game["id"]))[0]["state"] == "failed", "changing files is a switch of its own"
        told = str(llama.asked()[-1]["messages"])
        assert "about the project “game”" in told and "branch work" in told and "You can only read" in told
        assert history(api)["project"] == game["id"] and game["id"] in history(api)["sees"]["brains"]
        api(f"/api/minds/{game['mind']}", {"edit": True}, "PUT")
        test = ("pc_command", {"command": "python -m pytest"})
        use(llama, change, test)
        events = ask(api, "Jump higher")
        assert [s["state"] for s in steps(events)] == ["done", "asked"] and code.read_text(encoding="utf-8").endswith("return 4\n")
        step = steps(events)[0]
        assert (step["added"], step["removed"]) == (1, 1) and "-    return 3\n+    return 4" in step["diff"]
        question = asks(events)[0]
        assert question["always"] is True and "game" not in question["text"]
        assert api("/api/ask", {"id": question["id"], "yes": True, "always": True})[0] == 200
        assert api(f"/api/projects/{game['id']}/state")[1] == {"branch": "work", "open": 1, "edit": True, "commands": ["python -m pytest"]}
        use(llama, test, ("pc_command", {"command": "del player.py"}))
        assert [s["state"] for s in steps(ask(api, "Check it"))] == ["done", "asked"], "only exactly this command runs alone"
        found = api("/api/chat/changes?conversation_id=main")[1]["changes"]
        assert [(c["name"], c["added"], c["removed"], c["new"]) for c in found] == [("player.py", 1, 1, False)]
        assert api("/api/pc/undo", {"id": found[0]["undo"][0]})[0] == 200
        assert code.read_text(encoding="utf-8").endswith("return 3\n") and api("/api/chat/changes?conversation_id=main")[1]["changes"] == []
        use(llama, test)
        assert steps(ask(api, "Check it", "other"))[0]["state"] == "asked", "in another chat it asks"
        cookie = pair(api)
        asked = asks(ask(api, "Check it", "third"))[0]
        assert raw(api, "/api/ask", {"id": asked["id"], "yes": True, "always": True}, host=PHONE, cookie=cookie)[0] == 403
        yes(api, asked, False)
        assert api(f"/api/projects/{game['id']}/forget", {"command": "python -m pytest"})[1]["commands"] == []
        api(f"/api/brains/{game['id']}", method="DELETE")
        assert history(api)["project"] is None and text(ask(api, "Hello")) and results(llama) is not None


def test_on_the_screens(orbit, data, llama, calls, repo, size, tmp_path):  # noqa: F811
    photo, note = tmp_path / "cat.png", tmp_path / "plan.md"
    photo.write_bytes(PNG)
    note.write_text("We meet at the harbour.", encoding="utf-8")
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        llama.use(api)
        game = connect(api, repo)
        api(f"/api/minds/{game['mind']}", {"edit": True}, "PUT")
        page, errors = open_page(pw, api.url, size, "/#/chat")
        page.locator("input[type=file]").set_input_files([str(photo), str(note)])
        page.get_by_role("button", name="Take out plan.md").wait_for()
        page.get_by_role("button", name="Look at cat.png").wait_for()
        page.get_by_role("button", name="Internet").click()
        page.get_by_text("ORBIT stays off the internet in this chat.").wait_for()
        page.get_by_role("button", name="Project", exact=True).click()
        page.get_by_role("group", name="Project of this chat").get_by_role("button", name="game").click()
        page.get_by_role("group", name="Project of this chat").get_by_role("button", name="Done").click()
        use(llama, ("pc_file_edit", {"path": "player.py", "old": "return 3", "new": "return 4"}), pieces=("```python\ndef jump(): # up\n    return 4\n```",))
        page.get_by_label("Your message").fill("Jump higher")
        page.get_by_role("button", name="Ask", exact=True).click()
        ready(page)
        assert page.locator(".text pre .k", has_text="def").count() == 1
        page.get_by_role("button", name="1 file changed").click()
        page.locator(".changes .name").click()
        page.locator(".changes .new", has_text="return 4").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.reload()
        page.get_by_role("button", name="Look at cat.png").click()
        page.get_by_role("dialog", name="cat.png").get_by_role("button", name="Close").click()
        assert page.get_by_role("button", name="Internet").get_attribute("aria-pressed") == "false"
        page.get_by_role("button", name="Project game").wait_for()
        page.get_by_role("button", name="1 file changed").click()
        page.get_by_role("button", name="Undo the changes in player.py").click()
        page.locator(".changes").wait_for(state="detached")
        assert "return 3" in (repo / "player.py").read_text(encoding="utf-8")
        # What is written during an answer goes out right after it.
        llama.steer(tools=[], pieces=["one "] * 14, pause=0.2)
        page.get_by_label("Your message").fill("First")
        page.get_by_role("button", name="Ask", exact=True).click()
        page.get_by_role("button", name="Stop").wait_for()
        page.get_by_label("Your message").fill("Second")
        page.get_by_role("button", name="Send next").click()
        page.get_by_text("Next:").wait_for()
        page.locator(".mine", has_text="Second").wait_for()
        ready(page)
        assert page.get_by_text("Next:").count() == 0
        page.get_by_role("button", name="New").first.click()
        assert page.get_by_role("button", name="Internet").get_attribute("aria-pressed") == "true" and page.get_by_role("button", name="Project", exact=True).count() == 1
        assert not errors, errors


def test_nothing_lies_under_the_message_box(orbit, data, llama, size, tmp_path):  # noqa: F811
    note = tmp_path / "plan.md"
    note.write_text("We meet at the harbour.", encoding="utf-8")
    over = """at => { const a = document.querySelector(at).getBoundingClientRect(), b = document.querySelector('.composer').getBoundingClientRect();
        return a.bottom > b.top && a.right > b.left && a.left < b.right; }"""
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        llama.use(api)
        for n in range(9):
            api("/api/plan/tasks", {"title": f"Task {n}", "due_date": dt.date.today().isoformat()})
        page, errors = open_page(pw, api.url, size, "/#/brain")
        page.get_by_role("region", name="Your day").get_by_role("checkbox").first.wait_for()
        assert not page.evaluate(over, ".today")
        page.locator("input[type=file]").set_input_files(str(note))
        page.get_by_role("button", name="Take out plan.md").wait_for()
        page.wait_for_timeout(200)
        assert not page.evaluate(over, ".today"), "with a file in it the box is taller"
        llama.steer(pieces=["A long line of text.\n\n"] * 60)
        page.goto(api.url + "/#/chat")
        page.get_by_label("Your message").fill("Tell me a lot")
        page.get_by_role("button", name="Ask", exact=True).click()
        ready(page)
        page.locator(".thread").evaluate("e => { e.scrollTop = 0; }")
        page.get_by_role("button", name="Newest").wait_for()
        assert not page.evaluate(over, ".end")
        page.get_by_role("button", name="Newest").click()
        page.get_by_role("button", name="Newest").wait_for(state="detached")
        assert errors == []
