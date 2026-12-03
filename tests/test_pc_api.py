"""PC control from the chat: what runs at once, what asks first, and who may say yes."""
from __future__ import annotations

import json
import sqlite3
import time

import pytest
from test_memory_api import server
from test_phone_api import PHONE, ask, pair

APPS = [{"name": "Steam", "id": "steam"}, {"name": "Microsoft Word", "id": "word"}, {"name": "Microsoft Edge", "id": "edge"},
        {"name": "Editor", "id": "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"}]
FILES = [r"C:\Users\M\Desktop\Referat.docx", r"C:\Users\M\Schule\Referat alt.docx", r"C:\Users\M\Bilder\Urlaub.jpg"]
EXPIRED = "Diese Anfrage ist abgelaufen. Sag es bitte noch einmal."
ELSEWHERE = "Bestätigen geht nur dort, wo du gefragt hast."


@pytest.fixture(autouse=True)
def clean(orbit):
    orbit.fake({"reset": True, "loaded": []})
    yield
    orbit.fake({"reset": True, "loaded": []})


@pytest.fixture
def calls(tmp_path, monkeypatch):
    """The stand-in for Windows; calls() lists what ORBIT asked it to do."""
    state = tmp_path / "pc.json"
    state.write_text(json.dumps({"apps": APPS, "files": FILES, "packages": [{"name": "VLC media player", "id": "VideoLAN.VLC"}]}),
                     encoding="utf-8")
    monkeypatch.setenv("ORBIT_PC_FAKE", str(state))
    return lambda: json.loads(state.read_text(encoding="utf-8")).get("calls", [])


@pytest.fixture
def data(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    return folder


def chat(api, text, cookie=None):
    status, body, _ = ask(api, "/api/chat", {"message": text, "conversation_id": "main"}, host=PHONE if cookie else None, cookie=cookie)
    assert status == 200, body
    return body


def confirm(api, body, yes=True, cookie=None):
    status, answer, _ = ask(api, "/api/pc/confirm", {"id": body["pc"]["confirm"]["id"], "yes": yes},
                            host=PHONE if cookie else None, cookie=cookie)
    return status, answer


def done(calls, name):
    return [c for c in calls() if c[0] == name]


def test_apps_sites_and_sound_run_at_once(orbit, data, calls):
    with server(orbit, data) as api:
        assert chat(api, "Öffne Steam")["response"] == "Ich öffne „Steam“."
        assert chat(api, "Öffne Notepad")["response"] == "Ich öffne „Editor“.", "the Start menu id counts too"
        assert chat(api, "Öffne Microsoft")["response"] == "Meinst du „Microsoft Edge“ oder „Microsoft Word“? Schreib den genauen Namen."
        assert chat(api, "Öffne Fortnite")["response"] == "Kein Programm namens „Fortnite“ gefunden."
        assert done(calls, "open_app") == [["open_app", ["steam"]], ["open_app", ["Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"]]]
        chat(api, "Öffne YouTube")
        chat(api, "Lautstärke auf 30")
        assert chat(api, "Nächstes Lied")["response"] == "Nächstes Lied."
        assert calls()[-3:] == [["open_url", ["https://www.youtube.com"]], ["volume", ["set", 30]], ["media", ["next"]]]
        status, log, _ = ask(api, "/api/pc/log")
        assert status == 200 and [(e["origin"], e["result"]) for e in log["entries"][:3]] == [("pc", "done")] * 3
        assert "Nächstes Lied" in log["entries"][0]["text"]


def test_screenshots_and_found_files(orbit, data, calls):
    with server(orbit, data) as api:
        cookie = pair(api)
        image = chat(api, "Mach einen Screenshot")["pc"]["image"]
        assert image.startswith("/api/pc/screenshot/") and image.endswith(".png")
        status, raw, headers = ask(api, image, host=PHONE, cookie=cookie)
        assert status == 200 and raw.startswith(b"\x89PNG") and headers["Content-Type"] == "image/png"
        assert list((data / "Screenshots").glob("*.png"))
        for bad in ("/api/pc/screenshot/..%2Fsettings.json", "/api/pc/screenshot/x.txt", "/api/pc/screenshot/fehlt.png"):
            assert ask(api, bad)[0] == 404, bad

        found = chat(api, "Such die Datei Referat")["pc"]
        assert [(f["index"], f["name"], f["folder"]) for f in found["files"]] == [
            (0, "Referat.docx", r"C:\Users\M\Desktop"), (1, "Referat alt.docx", r"C:\Users\M\Schule")]
        assert ask(api, "/api/pc/open", {"search": found["search"], "index": 1})[:2] == (200, {"response": "Ich öffne „Referat alt.docx“."})
        assert done(calls, "open_path") == [["open_path", [FILES[1]]]]
        assert ask(api, "/api/pc/open", {"search": found["search"], "index": 0}, host=PHONE, cookie=cookie)[0] == 404, "another device's list"
        assert ask(api, "/api/pc/open", {"search": found["search"], "index": 7})[0] == 404
        chat(api, "Such die Datei Urlaub")
        assert ask(api, "/api/pc/open", {"search": found["search"], "index": 0})[0] == 404, "an older search"
        assert chat(api, "Such die Datei Steuer")["response"] == "Keine Datei mit „Steuer“ im Namen gefunden."
        assert len(done(calls, "open_path")) == 1


def test_shutdown_asks_once_and_only_where_it_was_asked(orbit, data, calls):
    with server(orbit, data) as api:
        cookie = pair(api)
        asked = chat(api, "Fahr den PC herunter")
        assert asked["response"] == "PC in 30 Sekunden herunterfahren?" and asked["pc"]["confirm"]["text"] == asked["response"]
        assert not done(calls, "power")
        assert confirm(api, asked, cookie=cookie) == (403, {"detail": ELSEWHERE})
        status, answer = confirm(api, asked)
        assert status == 200 and answer["response"] == "Der PC fährt in 30 Sekunden herunter." and answer["pc"]["cancel_power"] is True
        assert done(calls, "power") == [["power", ["shutdown", 30]]]
        assert confirm(api, asked) == (410, {"detail": EXPIRED}), "a second yes does nothing"
        assert ask(api, "/api/pc/cancel-power", {})[0] == 200 and done(calls, "cancel_power")

        asked = chat(api, "Starte den PC neu")
        assert confirm(api, asked, yes=False) == (200, {"response": "Abgebrochen. Nichts passiert."})
        assert confirm(api, asked) == (410, {"detail": EXPIRED})

        asked = chat(api, "Schließ Chrome")
        with sqlite3.connect(data / "Chats_und_Gedaechtnis" / "Datenbank" / "orbit.db") as con:
            con.execute("UPDATE pc_pending SET expires_at=?", (time.time() - 1,))
        assert confirm(api, asked) == (410, {"detail": EXPIRED}), "two minutes are over"
        assert ask(api, "/api/pc/confirm", {"id": "ausgedacht", "yes": True})[0] == 410

        asked = chat(api, "Ruhezustand", cookie=cookie)
        assert confirm(api, asked)[0] == 403, "the PC cannot say yes for the phone"
        assert confirm(api, asked, cookie=cookie)[0] == 200
        assert [c[1][0] for c in done(calls, "power")] == ["shutdown", "sleep"] and not done(calls, "close_app")
        results = [(e["origin"], e["result"]) for e in ask(api, "/api/pc/log")[1]["entries"]]
        assert ("pc", "cancelled") in results and (f"phone:{1}", "done") in results

    with server(orbit, data) as api:
        asked = chat(api, "Neustart")
    with server(orbit, data) as api:
        assert confirm(api, asked) == (410, {"detail": EXPIRED}), "a restart of ORBIT ends open questions"
        assert [c[1][0] for c in done(calls, "power")] == ["shutdown", "sleep"]


def test_files_outside_orbits_drive_ask_and_system_folders_never(orbit, data, calls, tmp_path, monkeypatch):
    system = tmp_path / "system"
    system.mkdir()
    monkeypatch.setenv("ProgramData", str(system))
    inside, outside, locked = data / "Tmp" / "a.txt", tmp_path / "outside" / "b.txt", system / "c.txt"
    for path in (inside, outside, locked):
        path.parent.mkdir(exist_ok=True)
        path.write_text("x")
    with server(orbit, data) as api:
        assert chat(api, f"Lösch die Datei {inside}")["response"] == f"„{inside}“ liegt im Papierkorb."
        asked = chat(api, f"Lösch die Datei {outside}")
        assert asked["response"] == f"„{outside}“ in den Papierkorb legen?"
        assert done(calls, "recycle") == [["recycle", [str(inside)]]]
        assert confirm(api, asked)[1]["response"] == f"„{outside}“ liegt im Papierkorb."
        assert chat(api, f"Lösch die Datei {locked}")["response"] == "Das fasse ich nicht an: Systemordner."
        assert chat(api, f"Lösch die Datei {data / 'fehlt.txt'}")["response"] == f"„{data / 'fehlt.txt'}“ gibt es nicht."
        assert chat(api, "Lösch die Datei notizen.txt")["response"].startswith("Schreib bitte den ganzen Pfad")
        own = data / "Chats_und_Gedaechtnis"
        assert chat(api, f"Lösch den Ordner {own}")["pc"]["confirm"]["text"] == f"„{own}“ in den Papierkorb legen?", "ORBIT's own data asks"
        assert done(calls, "recycle") == [["recycle", [str(inside)]], ["recycle", [str(outside)]]]
        assert ("pc", "refused") in [(e["origin"], e["result"]) for e in ask(api, "/api/pc/log")[1]["entries"]]


def test_install_asks_with_the_package_and_reports_back(orbit, data, calls):
    with server(orbit, data) as api:
        asked = chat(api, "Installier VLC")
        assert asked["response"] == "„VLC media player“ (VideoLAN.VLC) mit winget installieren?"
        assert chat(api, "Installier Gibtsnicht")["response"] == "Kein Programm namens „Gibtsnicht“ bei winget gefunden."
        status, answer = confirm(api, asked)
        assert status == 200 and "installiere „VLC media player“" in answer["response"]
        end = time.time() + 10
        while time.time() < end and "„VLC media player“ ist installiert." not in [m["content"] for m in api("/api/history")[1]["messages"]]:
            time.sleep(0.2)
        assert "„VLC media player“ ist installiert." in [m["content"] for m in api("/api/history")[1]["messages"]]
        assert done(calls, "install") == [["install", ["VideoLAN.VLC"]]]


def test_switches_the_planner_and_the_model(orbit, data, calls):
    with server(orbit, data) as api:
        cookie = pair(api)
        assert ask(api, "/api/settings/pc", {"enabled": False, "remote": True}, host=PHONE, cookie=cookie)[0] == 403
        assert ask(api, "/api/pc/log", host=PHONE, cookie=cookie)[0] == 403
        assert ask(api, "/api/settings/pc")[1] == {"enabled": True, "remote": True}
        api("/api/settings/pc", {"enabled": False, "remote": True})
        assert chat(api, "Öffne Steam")["response"] == "Die PC-Steuerung ist aus. Einschalten unter Einstellungen → PC-Steuerung."
        api("/api/settings/pc", {"enabled": True, "remote": False})
        assert chat(api, "Öffne Steam", cookie=cookie)["response"] == (
            "PC-Steuerung vom Handy und aus Telegram ist aus. Einschalten unter Einstellungen → PC-Steuerung.")
        assert ask(api, "/api/pc/cancel-power", {}, host=PHONE, cookie=cookie)[0] == 403
        assert done(calls, "open_app") == []
        assert chat(api, "Öffne Steam")["response"] == "Ich öffne „Steam“."

        api("/api/plan/tasks", {"title": "Referat"})
        assert chat(api, "Lösch die Aufgabe Referat")["response"] == "Gelöscht: Aufgabe „Referat“."

        orbit.fake({"pc": {"action": "volume", "mode": "down"}})
        assert chat(api, "mach mal die Musik leiser, ist zu laut")["response"] == "Leiser."
        orbit.fake({"pc": {"action": "run", "command": "del C:\\"}})
        chat(api, "kannst du das Programm für Bilder aufmachen")
        assert [c[0] for c in calls()].count("volume") == 1 and "run" not in [c[0] for c in calls()]
