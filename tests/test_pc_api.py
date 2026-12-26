"""PC control from the chat: what runs at once, what asks first, and who may say yes."""
from __future__ import annotations

import json
import sqlite3
import time

import pytest
from talk import known, offered, say
from test_memory_api import server, wait
from test_phone_api import PHONE, ask, pair

APPS = [{"name": "Steam", "id": "steam"}, {"name": "Microsoft Word", "id": "word"}, {"name": "Microsoft Edge", "id": "edge"},
        {"name": "Editor", "id": "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"}]
FILES = [r"C:\Users\M\Desktop\Referat.docx", r"C:\Users\M\Schule\Referat alt.docx", r"C:\Users\M\Bilder\Urlaub.jpg"]
EXPIRED = "This question is no longer valid. Ask ORBIT again."
ELSEWHERE = "You can only answer this where you were asked."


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


def done(calls, name):
    return [c for c in calls() if c[0] == name]


def test_apps_sites_and_sound_run_at_once(orbit, data, calls):
    with server(orbit, data) as api:
        opened = lambda what: say(orbit, api, f"Open {what}", ("pc_open", {"what": what})).result  # noqa: E731
        assert opened("Steam") == "Opening “Steam”."
        assert opened("Notepad") == "Opening “Editor”.", "the Start menu id counts too"
        assert opened("Microsoft") == "Do you mean “Microsoft Edge” or “Microsoft Word”? Give the exact name."
        assert opened("Fortnite") == "There is no program called “Fortnite”."
        assert done(calls, "open_app") == [["open_app", ["steam"]], ["open_app", ["Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"]]]
        opened("https://www.youtube.com")
        say(orbit, api, "Volume to 30", ("pc_media", {"action": "volume", "percent": 30}))
        assert say(orbit, api, "Next song", ("pc_media", {"action": "next"})).result == "Next song."
        assert calls()[-3:] == [["open_url", ["https://www.youtube.com"]], ["volume", ["set", 30]], ["media", ["next"]]]
        status, log, _ = ask(api, "/api/pc/log")
        assert status == 200 and [(e["origin"], e["result"]) for e in log["entries"][:3]] == [("pc", "done")] * 3
        assert "Next song" in log["entries"][0]["text"]


def test_screenshots_and_found_files(orbit, data, calls):
    with server(orbit, data) as api:
        find = lambda name: say(orbit, api, f"Find {name}", ("pc_files", {"action": "find", "name": name})).step  # noqa: E731
        cookie = pair(api)
        image = say(orbit, api, "Take a screenshot", ("pc_media", {"action": "screenshot"})).step["image"]
        assert image.startswith("/api/pc/screenshot/") and image.endswith(".png")
        status, raw, headers = ask(api, image, host=PHONE, cookie=cookie)
        assert status == 200 and raw.startswith(b"\x89PNG") and headers["Content-Type"] == "image/png"
        assert list((data / "Screenshots").glob("*.png"))
        for bad in ("/api/pc/screenshot/..%2Fsettings.json", "/api/pc/screenshot/x.txt", "/api/pc/screenshot/missing.png"):
            assert ask(api, bad)[0] == 404, bad

        found = find("Referat")
        assert [(f["index"], f["name"], f["folder"]) for f in found["files"]] == [
            (0, "Referat.docx", r"C:\Users\M\Desktop"), (1, "Referat alt.docx", r"C:\Users\M\Schule")]
        assert ask(api, "/api/pc/open", {"search": found["search"], "index": 1})[:2] == (200, {"response": "Opening “Referat alt.docx”."})
        assert done(calls, "open_path") == [["open_path", [FILES[1]]]]
        assert ask(api, "/api/pc/open", {"search": found["search"], "index": 0}, host=PHONE, cookie=cookie)[0] == 404, "another device's list"
        assert ask(api, "/api/pc/open", {"search": found["search"], "index": 7})[0] == 404
        find("Urlaub")
        assert ask(api, "/api/pc/open", {"search": found["search"], "index": 0})[0] == 404, "an older search"
        assert find("Steuer")["detail"] == "No file has “Steuer” in its name."
        assert len(done(calls, "open_path")) == 1


def test_shutdown_asks_once_and_only_where_it_was_asked(orbit, data, calls):
    with server(orbit, data) as api:
        power = lambda action, cookie=None: say(orbit, api, action, ("pc_power", {"action": action}), cookie=cookie).ask  # noqa: E731
        cookie = pair(api)
        asked = power("shutdown")
        assert asked["text"] == "Shut the PC down in 30 seconds?" and asked["kind"] == "pc"
        assert not done(calls, "power")
        assert yes(api, asked, cookie=cookie) == (403, {"detail": ELSEWHERE})
        status, answer = yes(api, asked)
        assert status == 200 and answer["response"] == "The PC shuts down in 30 seconds." and answer["pc"]["cancel_power"] is True
        assert done(calls, "power") == [["power", ["shutdown", 30]]]
        assert yes(api, asked) == (410, {"detail": EXPIRED}), "a second yes does nothing"
        assert ask(api, "/api/pc/cancel-power", {})[0] == 200 and done(calls, "cancel_power")

        asked = power("restart")
        assert yes(api, asked, False) == (200, {"response": "Cancelled. Nothing happened."})
        assert yes(api, asked) == (410, {"detail": EXPIRED})

        asked = say(orbit, api, "Close Chrome", ("pc_program", {"action": "close", "name": "Chrome"})).ask
        with sqlite3.connect(data / "Chats_und_Gedaechtnis" / "Datenbank" / "orbit.db") as con:
            con.execute("UPDATE pc_pending SET expires_at=?", (time.time() - 1,))
        assert yes(api, asked) == (410, {"detail": EXPIRED}), "two minutes are over"
        assert ask(api, "/api/pc/confirm", {"id": "made-up", "yes": True})[0] == 410

        asked = power("sleep", cookie)
        assert yes(api, asked)[0] == 403, "the PC cannot say yes for the phone"
        assert yes(api, asked, cookie=cookie)[0] == 200
        assert [c[1][0] for c in done(calls, "power")] == ["shutdown", "sleep"] and not done(calls, "close_app")
        results = [(e["origin"], e["result"]) for e in ask(api, "/api/pc/log")[1]["entries"]]
        assert ("pc", "cancelled") in results and ("phone:1", "done") in results
        asked = power("restart")

    with server(orbit, data) as api:
        assert yes(api, asked) == (410, {"detail": EXPIRED}), "a restart of ORBIT ends open questions"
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
        delete = lambda path: say(orbit, api, f"Delete {path}", ("pc_files", {"action": "delete", "path": str(path)}))  # noqa: E731
        assert delete(inside).result == f"“{inside}” is in the recycle bin."
        asked = delete(outside).ask
        assert asked["text"] == f"Put “{outside}” in the recycle bin?"
        assert done(calls, "recycle") == [["recycle", [str(inside)]]]
        assert yes(api, asked)[1]["response"] == f"“{outside}” is in the recycle bin."
        assert delete(locked).result == "ORBIT does not touch this: it is a system folder."
        assert delete(data / "missing.txt").result == f"“{data / 'missing.txt'}” does not exist."
        assert delete("notes.txt").result.startswith("The whole path is needed")
        own = data / "Chats_und_Gedaechtnis"
        assert delete(own).ask["text"] == f"Put “{own}” in the recycle bin?", "ORBIT's own data asks"
        assert done(calls, "recycle") == [["recycle", [str(inside)]], ["recycle", [str(outside)]]]
        assert ("pc", "refused") in [(e["origin"], e["result"]) for e in ask(api, "/api/pc/log")[1]["entries"]]


def test_install_asks_with_the_package_and_reports_back(orbit, data, calls):
    with server(orbit, data) as api:
        install = lambda name: say(orbit, api, f"Install {name}", ("pc_program", {"action": "install", "name": name}))  # noqa: E731
        asked = install("VLC").ask
        assert asked["text"] == "Install “VLC media player” (VideoLAN.VLC) with winget?"
        missing = install("Nosuchthing")
        assert missing.result == "winget has no program called “Nosuchthing”." and not missing.asks
        assert not done(calls, "install")
        status, answer = yes(api, asked)
        assert status == 200 and answer["response"].startswith("Installing “VLC media player”.")
        wait(lambda: "“VLC media player” is installed." in [m["content"] for m in api("/api/history")[1]["messages"]])
        assert done(calls, "install") == [["install", ["VideoLAN.VLC"]]]


def yes(api, ask_, answer=True, cookie=None):
    status, body, _ = ask(api, "/api/pc/confirm", {"id": ask_["id"], "yes": answer}, host=PHONE if cookie else None, cookie=cookie)
    return status, body


def test_the_switches(orbit, data, calls):
    with server(orbit, data) as api:
        steam = ("pc_open", {"what": "Steam"})
        cookie = pair(api)
        assert ask(api, "/api/settings/pc", {"enabled": False, "remote": True}, host=PHONE, cookie=cookie)[0] == 403
        assert ask(api, "/api/pc/log", host=PHONE, cookie=cookie)[0] == 403
        assert ask(api, "/api/settings/pc")[1] == {"enabled": True, "remote": True, "full": False}, "full access is never on by itself"
        assert ask(api, "/api/settings/pc", {"enabled": True, "remote": True, "full": True}, host=PHONE, cookie=cookie)[0] == 403
        api("/api/settings/pc", {"enabled": False, "remote": True})
        assert say(orbit, api, "Open Steam", steam).step["state"] == "failed"
        assert not [n for n in offered(orbit) if n.startswith("pc_")] and "controlling the PC (switched off" in known(orbit)
        api("/api/settings/pc", {"enabled": True, "remote": False})
        assert say(orbit, api, "Open Steam", steam, cookie=cookie).step["state"] == "failed"
        assert not [n for n in offered(orbit) if n.startswith("pc_")]
        assert ask(api, "/api/pc/cancel-power", {}, host=PHONE, cookie=cookie)[0] == 403
        assert done(calls, "open_app") == []
        assert say(orbit, api, "Open Steam", steam).result == "Opening “Steam”."
