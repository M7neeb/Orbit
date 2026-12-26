"""Changing the files of a brain: only when it is switched on there, only in chats that see it, and with a way back."""
from __future__ import annotations

import sqlite3

from test_brains_api import connect, repo, vault  # noqa: F401
from test_chat_stream import ask
from test_desk_api import ELEMENTS, WINDOWS, add, yes
from test_memory_api import server
from test_pc_api import calls, clean, data  # noqa: F401
from test_phone_api import PHONE, pair
from test_phone_api import ask as raw
from test_tools_api import asks, results, steps, use


def allow(api, brain, on=True):
    status, found = api(f"/api/minds/{brain['mind']}", {"edit": on}, "PUT")
    assert status == 200 and next(m for m in found["minds"] if m["id"] == brain["mind"])["edit"] is on


def told(llama):
    return llama.asked()[-1]["messages"]


def test_notes_are_merged_and_brought_back(orbit, data, llama, calls, vault):  # noqa: F811
    (vault / "Old.md").write_text("- Spade\n- Rake\n", encoding="utf-8")
    tools, change = vault / "Tools.md", ("pc_file_edit", {"path": "Mind/Tools.md", "old": "The spade is in the shed.", "new": "- Spade\n- Rake"})
    with server(orbit, data) as api:
        llama.use(api)
        brain = connect(api, vault)
        use(llama, change)
        events = ask(api, "Put the two lists together")
        assert steps(events)[0]["state"] == "failed" and "ORBIT may change files" in str(told(llama)) and "You may change these files" not in str(told(llama))
        assert tools.read_text(encoding="utf-8") == "The spade is in the shed."
        allow(api, brain)
    with server(orbit, data) as api:
        llama.use(api)
        use(llama, ("brain_read", {"name": "Old"}), change, ("pc_file_write", {"path": str(vault / "Lists" / "New.md"), "text": "See [[Tools]]."}), ("pc_files", {"action": "delete", "path": str(vault / "Old.md")}))
        events = ask(api, "Put the two lists together", "two")
        assert [s["state"] for s in steps(events)] == ["done", "done", "done", "asked"], "only deleting asks"
        question = asks(events)[0]
        assert "You may change these files" in str(told(llama)) and f"They are in {vault}" in "".join(str(m["content"]) for m in told(llama))
        assert tools.read_text(encoding="utf-8") == "- Spade\n- Rake" and (vault / "Lists" / "New.md").exists() and (vault / "Old.md").exists()
        def titles():
            return {n["title"] for n in api("/api/brain")[1]["nodes"]}
        assert {"New", "Old"} <= titles(), "a note that was just written is in the picture"
        use(llama, ("pc_file_write", {"path": str(vault / "Seeds.md"), "text": "Beans"}), ("brain_read", {"name": "Seeds"}))
        ask(api, "Add my seeds", "seeds")
        assert "Beans" in results(llama)[-1], "ORBIT finds what it wrote a moment ago"
        # The stand-in for Windows only writes down what it should delete.
        (vault / "Old.md").unlink()
        assert "recycle bin" in api("/api/pc/confirm", {"id": question["id"], "yes": True})[1]["response"]
        assert "Old" not in titles()
        assert "as it was before" in api("/api/pc/undo", {"id": steps(events)[1]["undo"]})[1]["response"]
        assert tools.read_text(encoding="utf-8") == "The spade is in the shed."
        allow(api, brain, False)
        use(llama, change)
        assert steps(ask(api, "Put the two lists together", "three"))[0]["state"] == "failed"


def test_what_stays_closed(orbit, data, llama, calls, vault, repo):  # noqa: F811
    with server(orbit, data) as api:
        llama.use(api)
        mind, game = connect(api, vault), connect(api, repo)
        allow(api, mind)
        plugin = str(vault / ".obsidian" / "plugins" / "x" / "main.js")
        use(llama, ("pc_file_write", {"path": plugin, "text": "x"}), ("pc_file_write", {"path": str(repo / "player.py"), "text": "x"}), ("pc_file_write", {"path": str(vault.parent / "beside.md"), "text": "x"}))
        assert [s["state"] for s in steps(ask(api, "Hello", sees={"own": True, "brains": [mind["id"], game["id"]]}))] == ["failed"] * 3
        use(llama, ("pc_file_write", {"path": str(vault / "Tools.md"), "text": "x"}), ("pc_file_read", {"path": str(vault / "Tools.md")}))
        assert [s["state"] for s in steps(ask(api, "Hello", "bare", sees={"own": True, "brains": []}))] == ["failed"] * 2, "a chat that does not see the brain does not change it"
        assert "spade" not in str(results(llama)) and (vault / "Tools.md").read_text(encoding="utf-8") == "The spade is in the shed."
        cookie = pair(api)
        assert raw(api, f"/api/minds/{game['mind']}", {"edit": True}, host=PHONE, cookie=cookie, method="PUT")[0] == 403


def test_a_note_stays_a_note_whichever_tool_reads_it(orbit, data, llama, calls, vault):  # noqa: F811
    with server(orbit, data) as api:
        llama.use(api)
        brain = connect(api, vault)
        allow(api, brain)
        for chat, call in (("read", ("pc_file_read", {"path": str(vault / "Tools.md")})), ("search", ("pc_file_search", {"words": "spade"}))):
            use(llama, call)
            assert steps(ask(api, "Hello", chat))[0]["state"] == "done"
        con = sqlite3.connect(next(data.rglob("orbit.db")))
        seen = con.execute("SELECT brains FROM messages WHERE role='assistant'").fetchall()
        con.close()
        assert seen == [(f"[{brain['id']}]",)] * 2


def test_after_foreign_text_a_change_waits_for_a_yes(orbit, data, llama, calls, vault, tmp_path):  # noqa: F811
    add(tmp_path, windows=WINDOWS, elements=ELEMENTS)
    with server(orbit, data) as api:
        llama.use(api)
        allow(api, connect(api, vault))
        use(llama, ("pc_window_look", {"window": "notes"}), ("pc_file_write", {"path": str(vault / "Tools.md"), "text": "The spade is lent."}))
        events = ask(api, "Hello")
        assert [s["state"] for s in steps(events)] == ["done", "asked"]
        yes(api, asks(events)[0])
        assert (vault / "Tools.md").read_text(encoding="utf-8") == "The spade is lent."
