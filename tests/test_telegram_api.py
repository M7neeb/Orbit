"""The optional Telegram bot: linking one account, chatting with ORBIT and reminders with buttons."""
from __future__ import annotations

import json

import pytest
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


def test_link_then_chat_from_telegram(orbit, tmp_path):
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
        assert wait(lambda: said(orbit))[0].startswith("Verbunden.")

        write(orbit, "Neue Aufgabe: Milch kaufen")
        reply = wait(lambda: [t for t in said(orbit) if t.startswith("Aufgabe gespeichert: Milch kaufen")])
        assert reply
        assert [t["title"] for t in api("/api/plan")[1]["tasks"]] == ["Milch kaufen"]
        history = [m["content"] for m in api("/api/history?conversation_id=main")[1]["messages"]]
        assert "Neue Aufgabe: Milch kaufen" in history, "Telegram writes to the main chat"

        write(orbit, "Neue Aufgabe: Fremde Aufgabe", chat=99, first="Fremd")
        write(orbit, "Neue Aufgabe: Danach")
        wait(lambda: [t for t in said(orbit) if t.startswith("Aufgabe gespeichert: Danach")])
        assert said(orbit, 99) == []
        assert "Fremde Aufgabe" not in [t["title"] for t in api("/api/plan")[1]["tasks"]]


def test_reminder_with_buttons_once(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        link(orbit, api)
        task = due_task(api, "Referat")
        tick(api)
        sent = [c for c in calls(orbit, "sendMessage") if c.get("reply_markup")]
        assert len(sent) == 1 and sent[0]["text"].startswith("Referat\n")
        buttons = sent[0]["reply_markup"]["inline_keyboard"][0]
        assert [b["text"] for b in buttons] == ["Erledigt", "In 1 Stunde"]
        tick(api)
        assert len([c for c in calls(orbit, "sendMessage") if c.get("reply_markup")]) == 1, "nothing comes twice"

        message_id = [i + 1 for i, c in enumerate(orbit.fake()["tg_calls"]) if c["body"].get("reply_markup")][0]
        press(orbit, buttons[0]["callback_data"], message_id)
        wait(lambda: calls(orbit, "answerCallbackQuery"))
        assert calls(orbit, "answerCallbackQuery")[0]["text"] == "Erledigt"
        assert calls(orbit, "editMessageReplyMarkup")[0]["message_id"] == message_id
        done = [t for t in api("/api/plan")[1]["tasks"] if t["id"] == task["id"]][0]
        assert done["done_at"], "Erledigt in Telegram ticks it off on the PC"
        assert not [d for d in api("/api/reminders/due")[1]["due"] if d["id"] == task["id"]], "and closes the PC reminder too"


def test_snooze_from_telegram(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        link(orbit, api)
        task = due_task(api, "Lernen")
        tick(api)
        press(orbit, f"snooze:task:{task['id']}", 2)
        wait(lambda: calls(orbit, "answerCallbackQuery"))
        assert calls(orbit, "answerCallbackQuery")[0]["text"] == "Kommt in einer Stunde wieder"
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


def test_outage_backs_off_and_recovers(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        link(orbit, api)
        orbit.fake({"tg_status": 500})
        wait(lambda: api("/api/telegram")[1]["problem"] == "offline")
        assert api("/api/chat", {"message": "Hallo"})[0] == 200, "the chat on the PC does not wait for Telegram"
        orbit.fake({"tg_status": 200})
        write(orbit, "Neue Aufgabe: Nach der Pause")
        wait(lambda: [t for t in said(orbit) if t.startswith("Aufgabe gespeichert: Nach der Pause")], seconds=30)
        assert api("/api/telegram")[1]["problem"] is None


def test_linked_after_restart_without_repeating_messages(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        link(orbit, api)
        write(orbit, "Neue Aufgabe: Einmal")
        wait(lambda: [t for t in said(orbit) if t.startswith("Aufgabe gespeichert: Einmal")])
    with server(orbit, tmp_path) as api:
        assert api("/api/telegram")[1]["linked"]
        write(orbit, "Neue Aufgabe: Zweimal")
        wait(lambda: [t for t in said(orbit) if t.startswith("Aufgabe gespeichert: Zweimal")])
        assert [t["title"] for t in api("/api/plan")[1]["tasks"]].count("Einmal") == 1


def test_unlink(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        old = link(orbit, api)
        assert api("/api/telegram/unlink", {})[0] == 200
        state = api("/api/telegram")[1]
        assert not state["linked"] and state["user"] is None and state["link_code"] not in (None, old)
        write(orbit, "Neue Aufgabe: Nach dem Trennen")
        write(orbit, f"/start {old}")
        write(orbit, f"/start {state['link_code']}")
        wait(lambda: api("/api/telegram")[1]["linked"])
        assert "Nach dem Trennen" not in [t["title"] for t in api("/api/plan")[1]["tasks"]], "an unlinked chat is not listened to"
        assert api("/api/telegram", {"enabled": False})[0] == 200
        assert api("/api/telegram")[1]["enabled"] is False


def test_telegram_settings_on_the_pc(orbit, tmp_path):
    sync = pytest.importorskip("playwright.sync_api")
    with server(orbit, tmp_path) as api, sync.sync_playwright() as pw:
        page = pw.chromium.launch().new_page(viewport={"width": 1440, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(api.url)
        page.wait_for_selector("#nav .nav")
        page.keyboard.press("Alt+0")
        section = page.locator("#tgSection")
        section.get_by_text("Nachrichten und Antworten laufen über die Server von Telegram.").wait_for()
        section.get_by_text("@BotFather").wait_for()
        section.locator("#tgToken").fill("123:falsch")
        section.get_by_role("button", name="Einschalten").click()
        section.get_by_text("Der Schlüssel passt nicht.").wait_for()
        section.locator("#tgToken").fill(TOKEN)
        section.get_by_role("button", name="Einschalten").click()
        start = section.locator("#tgCode")
        start.wait_for()
        assert "@orbit_test_bot" in section.inner_text()
        code = start.inner_text().split()[-1]
        assert code == api("/api/telegram")[1]["link_code"]
        write(orbit, f"/start {code}")
        section.get_by_text("Verbunden mit Muneeb (@muneeb)").wait_for(timeout=15000)
        section.get_by_role("button", name="Trennen").click()
        section.get_by_role("button", name="Wirklich trennen?").click()
        section.locator("#tgCode").wait_for()
        section.get_by_role("button", name="Ausschalten").click()
        section.get_by_text("Telegram ist aus.").wait_for()
        assert TOKEN not in page.content()
        assert not errors, errors


def test_pc_commands_from_telegram(orbit, tmp_path, monkeypatch):
    from test_pc_api import APPS, ELSEWHERE, FILES
    state = tmp_path / "pc.json"
    state.write_text(json.dumps({"apps": APPS, "files": FILES, "packages": []}), encoding="utf-8")
    monkeypatch.setenv("ORBIT_PC_FAKE", str(state))
    pc_calls = lambda: json.loads(state.read_text(encoding="utf-8")).get("calls", [])  # noqa: E731

    def sent(text):
        """The message ORBIT sent with this text, and the id Telegram gave it."""
        found = wait(lambda: [(i + 1, c["body"]) for i, c in enumerate(orbit.fake()["tg_calls"])
                              if c["method"] == "sendMessage" and c["body"]["text"].startswith(text)])
        return found[-1]

    with server(orbit, tmp_path) as api:
        link(orbit, api)
        write(orbit, "Mach einen Screenshot")
        photo = wait(lambda: calls(orbit, "sendPhoto"))[0]
        assert photo["chat_id"] == "42" and photo["size"] > 60 and photo["caption"].startswith("Hier ist der Screenshot.")

        write(orbit, "Fahr den PC herunter")
        message_id, asked = sent("PC in 30 Sekunden herunterfahren?")
        buttons = asked["reply_markup"]["inline_keyboard"][0]
        assert [b["text"] for b in buttons] == ["Ja, ausführen", "Abbrechen"]
        assert not [c for c in pc_calls() if c[0] == "power"], "nothing before the yes"
        press(orbit, buttons[0]["callback_data"], message_id)
        wait(lambda: ["power", ["shutdown", 30]] in pc_calls())
        stop_id, done = sent("Der PC fährt in 30 Sekunden herunter.")
        assert {"chat_id": 42, "message_id": message_id, "reply_markup": {"inline_keyboard": []}} in calls(orbit, "editMessageReplyMarkup")
        assert done["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "pcstop"
        press(orbit, "pcstop", stop_id)
        wait(lambda: ["cancel_power", []] in pc_calls())
        press(orbit, buttons[0]["callback_data"], message_id)
        sent("Diese Anfrage ist abgelaufen.")

        asked_on_pc = api("/api/chat", {"message": "Ruhezustand"})[1]["pc"]["confirm"]["id"]
        press(orbit, f"pcyes:{asked_on_pc}", 1)
        sent(ELSEWHERE)
        assert not [c for c in pc_calls() if c[:2] == ["power", ["sleep", 30]]], "the PC's question is answered at the PC"

        write(orbit, "Such die Datei Referat")
        message_id, found = sent("Gefunden (2):")
        rows = found["reply_markup"]["inline_keyboard"]
        assert [r[0]["text"] for r in rows] == ["Öffnen: Referat.docx", "Öffnen: Referat alt.docx"]
        press(orbit, rows[1][0]["callback_data"], message_id)
        wait(lambda: ["open_path", [FILES[1]]] in pc_calls())
        sent("Ich öffne „Referat alt.docx“.")
