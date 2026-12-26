"""The optional Telegram bot: linking one account, chatting with ORBIT and reminders with buttons."""
from __future__ import annotations

import json
import time

import pytest
from test_chat_stream import ask as chat
from test_memory_api import server, wait
from test_phone_api import PHONE, ask, pair
from test_push_api import due_task, tick

TOKEN = "111111:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw"


@pytest.fixture(autouse=True)
def clean(orbit, tmp_path, monkeypatch):
    monkeypatch.setenv("ORBIT_SECRETS_FILE", str(tmp_path / "secrets.json"))
    monkeypatch.setenv("ORBIT_TELEGRAM_API", orbit.ollama + "/tg")
    orbit.fake({"reset": True, "loaded": []})
    orbit.fake({"tg_token": TOKEN})
    yield
    orbit.fake({"reset": True, "loaded": []})


def write(orbit, text, chat=42, first="Muneeb"):
    orbit.fake({"tg_update": {"message": {"message_id": 1, "text": text, "chat": {"id": chat, "type": "private"},
                                          "from": {"id": chat, "first_name": first, "username": first.lower()}}}})


def press(orbit, data, message_id, chat=42):
    orbit.fake({"tg_update": {"callback_query": {"id": f"cb-{data}", "data": data, "from": {"id": chat},
                                                 "message": {"message_id": message_id, "chat": {"id": chat}}}}})


def calls(orbit, method):
    return [c["body"] for c in orbit.fake()["tg_calls"] if c["method"] == method]


def said(orbit, chat=42):
    return [c["text"] for c in calls(orbit, "sendMessage") if c["chat_id"] == chat]


def adds(llama, title):
    """The model answers the next message by adding this task."""
    llama.steer(tools=[[{"name": "task_add", "arguments": {"title": title}}]], pieces=[f"Added {title}."])


def tasks(api):
    return [t["title"] for t in api("/api/plan")[1]["tasks"]]


def link(orbit, api):
    status, body = api("/api/telegram", {"token": TOKEN, "enabled": True})
    assert status == 200, body
    code = api("/api/telegram")[1]["link_code"]
    write(orbit, f"/start {code}")
    wait(lambda: api("/api/telegram")[1]["linked"])
    return code


def test_off_until_switched_on(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        assert api("/api/telegram")[1] == {"enabled": False, "linked": False, "user": None, "bot": None, "link_code": None,
                                           "has_token": False, "problem": None}
        due_task(api, "Referat")
        tick(api)
        assert calls(orbit, "sendMessage") == []


def test_link_then_chat_from_telegram(orbit, tmp_path, llama):
    with server(orbit, tmp_path) as api:
        api("/api/telegram", {"token": TOKEN, "enabled": True})
        state = api("/api/telegram")[1]
        assert state["enabled"] and not state["linked"] and state["bot"] == "orbit_test_bot"
        code = state["link_code"]
        assert len(code) == 6 and code.isdigit()
        write(orbit, "/start 000000" if code != "000000" else "/start 111111", chat=5)
        write(orbit, "Hallo", chat=5)
        link(orbit, api)
        assert api("/api/telegram")[1]["user"] == "Muneeb (@muneeb)"
        assert said(orbit, 5) == [], "a wrong code gets no answer"
        assert wait(lambda: said(orbit))[0].startswith("Connected.")

        llama.use(api)
        adds(llama, "Buy milk")
        write(orbit, "I need milk")
        wait(lambda: "Added Buy milk." in said(orbit))
        assert tasks(api) == ["Buy milk"]
        last = api("/api/history?conversation_id=main")[1]["messages"]
        assert [m["content"] for m in last] == ["I need milk", "Added Buy milk."] and last[1]["steps"], "it is the same chat as in the app"

        adds(llama, "Stranger")
        write(orbit, "Add something", chat=99, first="Fremd")
        time.sleep(1)
        adds(llama, "Afterwards")
        write(orbit, "And one more")
        wait(lambda: "Added Afterwards." in said(orbit))
        assert said(orbit, 99) == [] and tasks(api) == ["Buy milk", "Afterwards"]


def test_no_model_and_a_failed_answer_are_said(orbit, tmp_path, llama):
    with server(orbit, tmp_path, default_model=None) as api:
        link(orbit, api)
        write(orbit, "Hello")
        wait(lambda: "Choose a model first, under Settings." in said(orbit))
        llama.use(api)
        llama.steer(context=1)
        write(orbit, "Hello again")
        assert len(wait(lambda: len(said(orbit)) == 3 and said(orbit))[-1]) > 10


def test_what_must_stay_on_the_pc_does_not_go_through_telegram(orbit, tmp_path, llama):
    vault = tmp_path / "Mind"
    (vault / ".obsidian").mkdir(parents=True)
    (vault / "Garden.md").write_text("The tomatoes stand on the south side.", encoding="utf-8")
    data = tmp_path / "data"
    data.mkdir()
    with server(orbit, data) as api:
        link(orbit, api)
        llama.use(api)
        number = api("/api/brains", {"path": str(vault)})[1]["brains"][0]["id"]
        prompt = lambda: json.dumps(llama.asked()[-1]["messages"])  # noqa: E731
        llama.steer(pieces=["On the south side."])
        chat(api, "Where do my tomatoes stand?")
        assert "south side" in prompt()
        llama.steer(pieces=["One."])
        write(orbit, "Where do my tomatoes stand?")
        wait(lambda: "One." in said(orbit))
        assert "south side" not in prompt(), "neither the note nor the answer that was made from it"
        api(f"/api/brains/{number}", {"offline": False}, "PUT")
        llama.steer(pieces=["Two."])
        write(orbit, "Where do my tomatoes stand?")
        wait(lambda: "Two." in said(orbit))
        assert "south side" in prompt()


def test_reminder_with_buttons_once(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        link(orbit, api)
        task = due_task(api, "Referat")
        tick(api)
        sent = [c for c in calls(orbit, "sendMessage") if c.get("reply_markup")]
        assert len(sent) == 1 and sent[0]["text"].startswith("Referat\n")
        buttons = sent[0]["reply_markup"]["inline_keyboard"][0]
        assert [b["text"] for b in buttons] == ["Done", "In 1 hour"]
        tick(api)
        assert len([c for c in calls(orbit, "sendMessage") if c.get("reply_markup")]) == 1, "nothing comes twice"

        message_id = [i + 1 for i, c in enumerate(orbit.fake()["tg_calls"]) if c["body"].get("reply_markup")][0]
        press(orbit, buttons[0]["callback_data"], message_id)
        wait(lambda: calls(orbit, "answerCallbackQuery"))
        assert calls(orbit, "answerCallbackQuery")[0]["text"] == "Done"
        assert calls(orbit, "editMessageReplyMarkup")[0]["message_id"] == message_id
        done = [t for t in api("/api/plan")[1]["tasks"] if t["id"] == task["id"]][0]
        assert done["done_at"], "Done in Telegram ticks it off on the PC"
        assert not [d for d in api("/api/reminders/due")[1]["due"] if d["id"] == task["id"]], "and closes the PC reminder too"


def test_snooze_from_telegram(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        link(orbit, api)
        task = due_task(api, "Lernen")
        tick(api)
        press(orbit, f"snooze:task:{task['id']}", 2)
        wait(lambda: calls(orbit, "answerCallbackQuery"))
        assert calls(orbit, "answerCallbackQuery")[0]["text"] == "Comes back in an hour"
        assert not [t for t in api("/api/plan")[1]["tasks"] if t["done_at"]]


def test_wrong_key_and_the_key_stays_secret(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        assert api("/api/telegram", {"token": "kein schluessel", "enabled": True}) == (400, {"detail": "Der Schlüssel passt nicht."})
        assert api("/api/telegram", {"token": "222222:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw", "enabled": True})[0] == 400
        assert api("/api/telegram", {"enabled": True}) == (400, {"detail": "Erst den Schlüssel von BotFather einfügen."})
        assert not api("/api/telegram")[1]["enabled"]
        link(orbit, api)
        cookie = pair(api)
        assert ask(api, "/api/telegram", host=PHONE, cookie=cookie)[0] == 403, "set up only at the PC"
        assert ask(api, "/api/telegram/unlink", {}, host=PHONE, cookie=cookie)[0] == 403
        seen = json.dumps([api(p)[1] for p in ("/api/telegram", "/api/settings/reminders", "/api/health", "/api/phone")])
        assert TOKEN not in seen and TOKEN.split(":")[1] not in seen
        assert TOKEN not in (tmp_path / "settings.json").read_text(encoding="utf-8")
        assert json.loads((tmp_path / "secrets.json").read_text(encoding="utf-8")) == {"telegram_bot_token": TOKEN}
    assert TOKEN.split(":")[1] not in "".join(p.read_text(encoding="utf-8", errors="replace") for p in tmp_path.rglob("*.log"))


def test_outage_backs_off_and_recovers(orbit, tmp_path, llama):
    with server(orbit, tmp_path) as api:
        link(orbit, api)
        llama.use(api)
        orbit.fake({"tg_status": 500})
        wait(lambda: api("/api/telegram")[1]["problem"] == "offline")
        assert chat(api, "Hello")[-1]["status"] == "done", "the chat on the PC does not wait for Telegram"
        orbit.fake({"tg_status": 200})
        write(orbit, "After the break")
        wait(lambda: "Answer to: After the break" in said(orbit), seconds=30)
        assert api("/api/telegram")[1]["problem"] is None


def test_linked_after_restart_without_repeating_messages(orbit, tmp_path, llama):
    with server(orbit, tmp_path) as api:
        link(orbit, api)
        llama.use(api)
        write(orbit, "Once")
        wait(lambda: "Answer to: Once" in said(orbit))
    with server(orbit, tmp_path) as api:
        assert api("/api/telegram")[1]["linked"]
        write(orbit, "Twice")
        wait(lambda: "Answer to: Twice" in said(orbit))
        assert said(orbit).count("Answer to: Once") == 1


def test_unlink(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        old = link(orbit, api)
        assert api("/api/telegram/unlink", {})[0] == 200
        state = api("/api/telegram")[1]
        assert not state["linked"] and state["user"] is None and state["link_code"] not in (None, old)
        write(orbit, "After disconnecting")
        write(orbit, f"/start {old}")
        write(orbit, f"/start {state['link_code']}")
        wait(lambda: api("/api/telegram")[1]["linked"])
        assert api("/api/history?conversation_id=main")[1]["messages"] == [], "an unlinked chat is not listened to"
        assert api("/api/telegram", {"enabled": False})[0] == 200
        assert api("/api/telegram")[1]["enabled"] is False


def test_telegram_settings_on_the_pc(orbit, tmp_path):
    sync = pytest.importorskip("playwright.sync_api")
    with server(orbit, tmp_path) as api, sync.sync_playwright() as pw:
        page = pw.chromium.launch().new_page(viewport={"width": 1440, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(api.url + "/#/settings/telegram")
        page.get_by_role("link", name="@BotFather").wait_for()
        page.get_by_label("Key from BotFather").fill(TOKEN)
        page.get_by_role("button", name="Connect").click()
        page.get_by_role("heading", name="Connect your chat").wait_for()
        code = page.locator(".code").inner_text()
        assert code == "/start " + api("/api/telegram")[1]["link_code"]
        write(orbit, code)  # exactly what the screen says
        page.get_by_text("Muneeb").first.wait_for(timeout=15000)
        page.get_by_role("button", name="Disconnect this chat").click()
        page.get_by_role("group").get_by_role("button", name="Disconnect").click()
        page.locator(".code").wait_for()
        assert page.locator(".code").inner_text() != code, "a used code is not shown again"
        assert TOKEN not in page.content()
        assert not errors, errors


def test_the_pc_from_telegram(orbit, tmp_path, monkeypatch, llama):
    from test_pc_api import APPS, FILES
    state = tmp_path / "pc.json"
    state.write_text(json.dumps({"apps": APPS, "files": FILES, "packages": []}), encoding="utf-8")
    monkeypatch.setenv("ORBIT_PC_FAKE", str(state))
    pc_calls = lambda: json.loads(state.read_text(encoding="utf-8")).get("calls", [])  # noqa: E731

    def sent(check):
        """The newest message ORBIT sent that fits, and the id Telegram gave it."""
        return wait(lambda: [(i + 1, c["body"]) for i, c in enumerate(orbit.fake()["tg_calls"]) if c["method"] == "sendMessage" and check(c["body"])])[-1]

    def does(tool, **arguments):
        llama.steer(tools=[[{"name": tool, "arguments": arguments}]], pieces=["Fine."])

    with server(orbit, tmp_path) as api:
        link(orbit, api)
        llama.use(api)
        does("pc_media", action="screenshot")
        write(orbit, "Take a picture of the screen")
        photo = wait(lambda: calls(orbit, "sendPhoto"))[0]
        assert photo["chat_id"] == "42" and photo["size"] > 60

        does("pc_power", action="shutdown")
        write(orbit, "Shut it down")
        message_id, asked = sent(lambda b: b.get("reply_markup"))
        buttons = asked["reply_markup"]["inline_keyboard"][0]
        assert [b["text"] for b in buttons] == ["Yes", "Cancel"]
        assert not [c for c in pc_calls() if c[0] == "power"], "nothing before the yes"
        press(orbit, buttons[0]["callback_data"], message_id)
        wait(lambda: ["power", ["shutdown", 30]] in pc_calls())
        stop_id, _ = sent(lambda b: "pcstop" in json.dumps(b.get("reply_markup") or {}))
        assert {"chat_id": 42, "message_id": message_id, "reply_markup": {"inline_keyboard": []}} in calls(orbit, "editMessageReplyMarkup")
        press(orbit, "pcstop", stop_id)
        wait(lambda: ["cancel_power", []] in pc_calls())

        does("pc_files", action="find", name="Referat")
        write(orbit, "Where is my Referat?")
        message_id, found = sent(lambda b: "Referat.docx" in json.dumps(b.get("reply_markup") or {}))
        rows = found["reply_markup"]["inline_keyboard"]
        assert [r[0]["text"] for r in rows] == ["Open: Referat.docx", "Open: Referat alt.docx"]
        press(orbit, rows[1][0]["callback_data"], message_id)
        wait(lambda: ["open_path", [FILES[1]]] in pc_calls())


def test_a_command_goes_on_after_the_yes(orbit, tmp_path, llama):
    with server(orbit, tmp_path) as api:
        link(orbit, api)
        llama.use(api)
        llama.steer(tools=[[{"name": "pc_command", "arguments": {"command": "Write-Output walrus"}}]], pieces=["Press the button."])
        write(orbit, "Run it")
        wait(lambda: any(c.get("reply_markup") and "Write-Output walrus" in c["text"] for c in calls(orbit, "sendMessage")))
        button = [c for c in calls(orbit, "sendMessage") if c.get("reply_markup")][-1]["reply_markup"]["inline_keyboard"][0][0]
        llama.steer(pieces=["It said walrus."])
        press(orbit, button["callback_data"], 5)
        wait(lambda: "It said walrus." in said(orbit), seconds=40)
        assert "walrus" in json.dumps(llama.asked()[-1]["messages"][-2:]), "the model hears what came of it"
