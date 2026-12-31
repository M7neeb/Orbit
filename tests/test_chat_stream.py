"""The live chat: progress and speed, stopping, closing the window, crashes, long chats, retry and edit."""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import REPO
from test_memory_api import server, wait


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


class Watch:
    """A window that watches an answer: reads line by line, and can be closed."""

    def __init__(self, api, body=None, path="/api/chat/stream"):
        data = json.dumps(body).encode() if body is not None else None
        self.response = urllib.request.urlopen(urllib.request.Request(api.url + path, data, {"Content-Type": "application/json"}), timeout=60)

    def until(self, kind):
        got = []
        for line in self.response:
            got.append(json.loads(line))
            if got[-1]["type"] == kind:
                break
        return got

    def rest(self):
        return [json.loads(line) for line in self.response]

    def close(self):
        self.response.close()


def ask(api, message="Hello", chat="main", **more):
    return Watch(api, {"message": message, "conversation_id": chat, **more}).rest()


def history(api, chat="main"):
    return api(f"/api/history?conversation_id={chat}")[1]


def text(events):
    return "".join(e["text"] for e in events if e["type"] == "text")


def test_progress_text_speed_and_what_is_saved(orbit, data, llama):
    llama.steer(reading=4)
    with server(orbit, data) as api:
        llama.use(api)
        events = ask(api, "How are you?")
        kinds = [e["type"] for e in events]
        assert kinds[0] == "start" and kinds.index("loading") < kinds.index("reading") < kinds.index("text") and kinds[-1] == "end"
        reading = [e for e in events if e["type"] == "reading"]
        assert len(reading) == 5 and reading[-1]["done"] == reading[-1]["total"] > 0
        assert text(events) == "Answer to: How are you?"
        assert events[-1]["status"] == "done" and events[-1]["stats"]["write_per_s"] == 10.0 and events[-1]["stats"]["model"] == "Qwen4-35B"
    with server(orbit, data) as api:
        user, answer = history(api)["messages"]
        assert (user["content"], answer["content"], answer["status"]) == ("How are you?", "Answer to: How are you?", "done")
        assert answer["stats"]["write_per_s"] == 10.0 and answer["id"] == events[0]["answer_id"]


def test_ollama_never_gets_an_invented_percent(orbit, data):
    with server(orbit, data) as api:
        reading = [e for e in ask(api) if e["type"] == "reading"]
        assert reading == [{"type": "reading", "done": 0, "total": 0}]


def test_closing_the_window_does_not_end_the_answer(orbit, data, llama):
    llama.steer(pieces=["one ", "two ", "three ", "four"], pause=0.3)
    with server(orbit, data) as api:
        llama.use(api)
        first = Watch(api, {"message": "Count"})
        first.until("text")
        first.close()
        assert history(api)["running"] and api("/api/conversations")[1]["conversations"][0]["running"]
        back = Watch(api, path="/api/chat/stream/main").rest()
        assert back[0]["type"] == "start" and text(back) == "one two three four" and back[-1]["status"] == "done"
        assert history(api)["messages"][-1]["content"] == "one two three four" and not history(api)["running"]
        with pytest.raises(urllib.error.HTTPError):
            Watch(api, path="/api/chat/stream/main")


def test_stop_while_reading_and_while_writing(orbit, data, llama):
    llama.steer(reading=40, pause=0.5)
    with server(orbit, data) as api:
        llama.use(api)
        window = Watch(api, {"message": "Long question"})
        window.until("reading")
        started = time.monotonic()
        assert api("/api/chat/stop", {"conversation_id": "main"})[1] == {"ok": True, "stopped": True}
        assert time.monotonic() - started < 2
        assert window.rest()[-1]["status"] == "stopped"

        llama.steer(pieces=["kept ", "lost ", "lost"], pause=0.7, reading=1)
        window = Watch(api, {"message": "Again"})
        window.until("text")
        with ThreadPoolExecutor(3) as many:  # an impatient finger
            assert all(r[0] == 200 for r in many.map(lambda _: api("/api/chat/stop", {"conversation_id": "main"}), range(3)))
        window.rest()
        last = history(api)["messages"][-1]
        assert last["status"] == "stopped" and last["content"].startswith("kept") and not last["content"].endswith("lost lost")

        llama.steer()
        assert ask(api, "Next")[-1]["status"] == "done"
        assert api("/api/chat/stop", {"conversation_id": "main"})[1]["stopped"] is False


def test_stopping_at_once(orbit, data, llama):
    llama.steer(pause=0.3)
    with server(orbit, data) as api:
        llama.use(api)
        for _ in range(3):
            window = Watch(api, {"message": "Hi"})
            assert api("/api/chat/stop", {"conversation_id": "main"})[0] == 200
            assert window.rest()[-1]["type"] == "end"
        assert not history(api)["running"]


def test_a_crash_of_the_program_keeps_the_text_and_the_next_question_works(orbit, data, llama):
    llama.steer(pieces=["Half ", "an ", "answer"], die_after=2)
    with server(orbit, data) as api:
        llama.use(api)
        end = ask(api)[-1]
        assert end["status"] == "failed" and end["error"]
        last = history(api)["messages"][-1]
        assert last["content"] == "Half an" and last["status"] == "failed" and last["error"] == end["error"]
        llama.steer()
        again = ask(api, retry_of=last["id"])
        assert again[-1]["status"] == "done"
        assert [m["content"] for m in history(api)["messages"]] == ["Hello", "Answer to: Hello"]


def test_a_long_chat_drops_the_oldest_and_never_the_question(orbit, data, llama):
    llama.steer(pieces=["ok"], context=60)
    with server(orbit, data) as api:
        llama.use(api)
        base = len(ask(api, "a b c")) and sum(len(m["content"].split()) for m in llama.asked()[-1]["messages"])
        llama.steer(pieces=["ok"], context=base + 40)
        for n in range(6):
            assert ask(api, f"question {n} " + "word " * 15)[-1]["status"] == "done"
        sent = next(a["messages"] for a in reversed(llama.asked()) if "</notes>" in a["messages"][-1]["content"])
        assert "</notes>\n\nquestion 5" in sent[-1]["content"] and not any("question 0" in m["content"] for m in sent)
        assert sent[1]["role"] == "user"
        end = ask(api, "word " * 200)[-1]
        assert end["status"] == "failed" and "too long" in end["error"]


def test_two_chats_answer_one_after_the_other(orbit, data, llama):
    llama.steer(pieces=["a", "b"], pause=1.5)
    with server(orbit, data) as api:
        llama.use(api)
        one = Watch(api, {"message": "One", "conversation_id": "one"})
        one.until("reading")
        with pytest.raises(urllib.error.HTTPError) as busy:
            Watch(api, {"message": "Too early", "conversation_id": "one"})
        assert busy.value.code == 409
        two = Watch(api, {"message": "Two", "conversation_id": "two"})
        assert two.until("waiting")[-1]["type"] == "waiting"
        order, threads = [], []
        for name, window in (("one", one), ("two", two)):
            threads.append(threading.Thread(target=lambda n=name, w=window: (w.rest(), order.append(n))))
            threads[-1].start()
        [t.join() for t in threads]
        assert order == ["one", "two"]


def test_retry_replaces_only_a_better_answer(orbit, data, llama):
    llama.steer(pieces=["first"])
    with server(orbit, data) as api:
        llama.use(api)
        old = ask(api)[0]["answer_id"]
        llama.steer(context=1)
        failed = ask(api, retry_of=old)[-1]
        assert failed["status"] == "failed" and failed["kept_old"]
        assert [m["content"] for m in history(api)["messages"]] == ["Hello", "first"]
        llama.steer(pieces=["second"])
        assert ask(api, retry_of=old)[-1]["kept_old"] is False
        assert [m["content"] for m in history(api)["messages"]] == ["Hello", "second"]
        assert "first" not in json.dumps(llama.asked()[-1]["messages"])
        with pytest.raises(urllib.error.HTTPError) as gone:
            ask(api, retry_of=old)
        assert gone.value.code == 409


def test_a_retry_that_dies_halfway_keeps_the_good_answer(orbit, data, llama):
    llama.steer(pieces=["first"])
    with server(orbit, data) as api:
        llama.use(api)
        old = ask(api)[0]["answer_id"]
        llama.steer(pieces=["half", " of", " it"], die_after=2, pause=0.1)
        end = ask(api, retry_of=old)[-1]
        assert end["status"] == "failed" and end["kept_old"]
        assert [m["content"] for m in history(api)["messages"]] == ["Hello", "first"]


def test_an_edit_that_cannot_be_saved_loses_nothing(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        first = ask(api, "one")[0]["user_id"]
        ask(api, "two")
        before = [m["content"] for m in history(api)["messages"]]
        with sqlite3.connect(data / "Chats_und_Gedaechtnis" / "Datenbank" / "orbit.db") as con:
            con.execute("CREATE TRIGGER full BEFORE INSERT ON messages BEGIN SELECT RAISE(ABORT, 'disk full'); END")
        with pytest.raises(urllib.error.HTTPError):
            ask(api, "changed", edit_of=first)
        assert [m["content"] for m in history(api)["messages"]] == before


def test_edit_cuts_everything_after_the_message(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        ask(api, "one")
        second = ask(api, "two")[0]["user_id"]
        ask(api, "three")
        ask(api, "two, but better", edit_of=second)
        assert [m["content"] for m in history(api)["messages"]] == ["one", "Answer to: one", "two, but better", "Answer to: two, but better"]
        with sqlite3.connect(data / "Chats_und_Gedaechtnis" / "Datenbank" / "orbit.db") as con:
            assert con.execute("SELECT COUNT(*) FROM messages_fts WHERE content LIKE '%three%'").fetchone()[0] == 0


def test_orbit_closed_in_the_middle(orbit, data, llama):
    llama.steer(pieces=["x"] * 50, pause=0.3)
    with server(orbit, data) as api:
        llama.use(api)
        Watch(api, {"message": "Hello"}).until("text")
        with sqlite3.connect(data / "Chats_und_Gedaechtnis" / "Datenbank" / "orbit.db") as con:
            assert con.execute("SELECT status,forgotten FROM messages WHERE role='assistant'").fetchone() == ("running", 1)
    llama.steer()
    with server(orbit, data) as api:
        last = history(api)["messages"][-1]
        assert last["status"] in ("failed", "stopped") and not history(api)["running"]
        assert ask(api, retry_of=last["id"])[-1]["status"] == "done"


def test_learning_waits_for_a_quiet_moment_and_survives_a_restart(orbit, data):
    orbit.fake({"facts": ["Likes tea."]})
    with server(orbit, data, memory_auto=True, learn_after_s=60) as api:
        ask(api, "I like tea.")
        assert api("/api/memory")[1]["memories"] == []
    config = data / "settings.json"
    config.write_text(json.dumps({**json.loads(config.read_text(encoding="utf-8")), "learn_after_s": 0.2}), encoding="utf-8")
    with server(orbit, data) as api:
        assert wait(lambda: api("/api/memory")[1]["memories"])[0]["text"] == "Likes tea."


def test_rename_think_and_delete_while_answering(orbit, data, llama):
    llama.steer(pieces=["x"] * 20, pause=0.2)
    with server(orbit, data) as api:
        llama.use(api)
        api("/api/engine", {"think": True})
        window = Watch(api, {"message": "Hello"})
        window.until("text")
        assert llama.asked()[-1]["chat_template_kwargs"] == {"enable_thinking": True}
        assert api("/api/conversations/main", {"title": "  Tea   time "}, "PUT")[1]["title"] == "Tea time"
        assert api("/api/conversations/nope", {"title": "x"}, "PUT")[0] == 404
        assert api("/api/conversations/main", method="DELETE")[0] == 200
        left = history(api)
        assert api("/api/conversations")[1]["conversations"] == [] and (left["messages"], left["running"]) == ([], False)
        assert left["sees"] == {"own": True, "brains": []}, "nothing chosen in it is left"


def database(data):
    return sqlite3.connect(data / "Chats_und_Gedaechtnis" / "Datenbank" / "orbit.db")


def test_a_power_cut_keeps_what_was_written(orbit, data, llama):
    llama.steer(pieces=[f"w{n} " for n in range(60)], pause=0.25)
    with server(orbit, data) as api:
        llama.use(api)
        window = Watch(api, {"message": "Tell me a lot"})
        window.until("text")
        wait(lambda: "w5" in database(data).execute("SELECT content FROM messages WHERE role='assistant'").fetchone()[0])
        assert database(data).execute("SELECT forgotten FROM messages WHERE role='assistant'").fetchone() == (1,), "not in other chats while it is written"
    with server(orbit, data) as api:
        last = history(api)["messages"][-1]
        assert "w5" in last["content"] and last["status"] in ("failed", "stopped")


def test_a_full_disk_does_not_block_the_chat(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        ask(api, "one")
        with database(data) as con:
            con.execute("CREATE TRIGGER full BEFORE UPDATE OF status ON messages BEGIN SELECT RAISE(ABORT, 'disk full'); END")
        end = ask(api, "two")[-1]
        assert end["status"] == "failed" and "could not be saved" in end["error"]
        after = history(api)
        assert after["running"] is False and after["messages"][-1]["status"] == "failed"
        with database(data) as con:
            con.execute("DROP TRIGGER full")
        assert ask(api, "three")[-1]["status"] == "done"


def test_a_retry_that_breaks_off_after_a_tool_keeps_the_old_answer(orbit, data, llama):
    llama.steer(pieces=["first"])
    with server(orbit, data) as api:
        llama.use(api)
        old = ask(api, "Note milk")[0]["answer_id"]
        note = [[{"name": "note_save", "arguments": {"text": "Milk"}}]]
        llama.steer(tools=note, refuse_after=1)
        assert ask(api, retry_of=old)[-1]["status"] == "failed"
        kept = history(api)["messages"]
        assert [m["content"] for m in kept] == ["Note milk", "first", ""] and kept[-1]["steps"][0]["state"] == "done"
        llama.steer(pieces=["second"])
        ask(api, retry_of=kept[-1]["id"])
        assert [m["content"] for m in history(api)["messages"]] == ["Note milk", "second"]


def test_what_was_forgotten_is_not_learned_afterwards(orbit, data):
    orbit.fake({"facts": ["Likes tea."]})
    with server(orbit, data, memory_auto=True, learn_after_s=8) as api:
        ask(api, "I like tea.")
        ask(api, "I like tea.", chat="other")
        with database(data) as con:
            assert con.execute("SELECT COUNT(*) FROM messages WHERE learn=1").fetchone() == (2,)
            con.execute("UPDATE messages SET forgotten=1 WHERE role='user'")
        wait(lambda: database(data).execute("SELECT COUNT(*) FROM messages WHERE learn=1").fetchone() == (0,), 40)
        assert api("/api/memory")[1]["memories"] == []


def test_a_number_nothing_can_have_is_refused(orbit, data):
    with server(orbit, data) as api:
        for name in ("retry_of", "edit_of"):
            with pytest.raises(urllib.error.HTTPError) as refused:
                ask(api, **{name: 2 ** 63})
            assert refused.value.code == 422


INSIDE = """
import asyncio, sys
from backend import main as orbit  # first: the others are loaded by it
from backend import chat_stream as chat, tools

def cut_until_nothing_is_left():
    done = [{"role": "tool", "content": "x" * 500} for _ in range(3)]
    for _ in range(20):
        if not chat.shorten(done, sum(len(m["content"]) for m in done) // 2):
            return
    raise SystemExit("shorten never ends")

async def an_action_that_outlasts_stop():
    orbit.init_db()
    chat.FINISH_S = 0.1
    orbit.chat_model = lambda: "test"
    go = asyncio.Event()
    async def slow(*_):
        await go.wait()
        return tools.Result("Added as id 1.")
    tools.call = slow
    async def answer(run):
        run.turn = tools.Turn("pc", run.conversation_id, run.question)
        await chat.use(run, [{"id": "a", "name": "task_add", "arguments": {"title": "Milk"}}], [tools.TOOLS["task_add"]], [])
    chat.answer = answer
    run = chat.begin(chat.StreamRequest(message="Add milk"), None)
    while not run.steps:
        await asyncio.sleep(0.01)
    await chat.chat_stop(chat.StopRequest(conversation_id="main"))
    go.set()
    await asyncio.sleep(0.3)
    step = (await orbit.history())["messages"][-1]["steps"][0]
    assert (step["state"], step["detail"]) == ("done", "Added as id 1."), step

cut_until_nothing_is_left()
asyncio.run(an_action_that_outlasts_stop())
"""


def test_cutting_ends_and_a_late_action_is_still_recorded(data):
    config = data / "settings.json"
    config.write_text("{}", encoding="utf-8")
    done = subprocess.run([sys.executable, "-c", INSIDE], cwd=REPO / "payload" / "Anwendung", capture_output=True, text=True, timeout=60,
                          env={**os.environ, "ORBIT_DATA_ROOT": str(data), "ORBIT_CONFIG": str(config)})
    assert done.returncode == 0, done.stderr[-2000:]


def fill(api, chat="main", facts=("My cat is called Miro", "I live in Hagen")):
    for fact in facts:
        ask(api, fact, chat)


def test_compact_replaces_the_older_messages(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        fill(api)
        llama.steer(pieces=["- Cat: ", "Miro"], reading=4)
        events = ask(api, "the cat", compact=True)
        assert events[0]["compact"] and events[-1]["status"] == "done" and text(events) == "- Cat: Miro"
        assert any(e["type"] == "reading" for e in events)
        sent = llama.asked()[-1]["messages"][-1]["content"]
        assert "User: My cat is called Miro" in sent and "I live in Hagen" in sent and "kept in any case: the cat" in sent
        shown = history(api)["messages"]
        assert len(shown) == 5 and shown[-1]["summary"] == 1, "nothing is taken off the screen"

        llama.steer()
        assert ask(api, "What is it called?")[-1]["status"] == "done"
        sent = [m["content"] for m in llama.asked()[-1]["messages"]]
        assert "- Cat: Miro" in sent[1] and not any("I live in Hagen" in m for m in sent)
        ask(api, "And now?")
        sent = [m["content"] for m in llama.asked()[-1]["messages"]]
        assert "- Cat: Miro" in sent[1] and any("What is it called?" in m for m in sent)
        # The summary itself is not found from other chats, and is no answer to write again.
        assert not any("- Cat" in m["content"] for m in api("/api/memory/search?q=Cat")[1]["messages"])


def test_compact_twice_and_with_nothing_new(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        with pytest.raises(urllib.error.HTTPError) as none:
            ask(api, "", compact=True)
        assert none.value.code == 400
        fill(api)
        llama.steer(pieces=["first summary"])
        ask(api, "", compact=True)
        with pytest.raises(urllib.error.HTTPError):
            ask(api, "", compact=True)
        with pytest.raises(urllib.error.HTTPError):
            ask(api, retry_of=history(api)["messages"][-1]["id"])
        llama.steer()
        ask(api, "Something new")
        llama.steer(pieces=["second summary"])
        ask(api, "", compact=True)
        sent = llama.asked()[-1]["messages"][-1]["content"]
        assert "first summary" in sent and "Something new" in sent and "Miro" not in sent


def test_a_compact_that_breaks_off_changes_nothing(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        fill(api)
        before = history(api)["messages"]
        llama.steer(pieces=["half ", "a ", "summary"], pause=0.4)
        watch = Watch(api, {"message": "", "compact": True})
        watch.until("text")
        assert api("/api/chat/stop", {"conversation_id": "main"})[1]["stopped"]
        assert watch.rest()[-1]["status"] == "stopped" and history(api)["messages"] == before
        llama.steer(pieces=["half ", "a ", "summary"], die_after=1)
        end = ask(api, "", compact=True)[-1]
        assert end["status"] == "failed" and end["error"] and history(api)["messages"] == before
        llama.steer()
        ask(api, "Go on")
        assert any("Miro" in m["content"] for m in llama.asked()[-1]["messages"])


def test_a_chat_longer_than_the_context_is_summed_up_in_parts(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        fill(api, facts=[f"Fact {n} " + "word " * 60 for n in range(6)])
        llama.steer(pieces=["short"], context=260)
        assert ask(api, "", compact=True)[-1]["status"] == "done"
        parts = [m["messages"][-1]["content"] for m in llama.asked() if "sum up a conversation" in m["messages"][0]["content"]]
        read = "".join(p for p in parts if len(" ".join(p.split()).split()) < 260)
        assert all(f"User: Fact {n}" in read for n in range(6))
        assert [m["content"] for m in history(api)["messages"] if m["summary"]] == ["short"]


def test_forgetting_and_editing_undo_the_summary(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        fill(api)
        first = history(api)["messages"][0]["id"]
        llama.steer(pieces=["The cat is Miro"])
        ask(api, "", compact=True)
        llama.steer(tools=[[{"name": "forget", "arguments": {"about": "Miro"}}]])
        forget = next(e["ask"] for e in ask(api, "Forget everything about Miro", chat="other") if e["type"] == "ask")
        assert api("/api/ask", {"id": forget["id"], "yes": True})[0] == 200
        llama.steer()
        ask(api, "What do you know?")
        assert not any("Miro" in m["content"] for m in llama.asked()[-1]["messages"])
        assert not any(m["summary"] for m in history(api)["messages"])
        llama.steer(pieces=["Hagen it is"])
        ask(api, "", compact=True)
        llama.steer()
        ask(api, "I live in Bonn", edit_of=first)
        assert len(history(api)["messages"]) == 2 and not any("Hagen" in m["content"] for m in llama.asked()[-1]["messages"])


def test_a_long_chat_says_what_no_longer_fits_and_keeps_the_summary(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        fill(api)
        llama.steer(pieces=["The cat is Miro"])
        ask(api, "", compact=True)
        llama.steer(pieces=["ok"])
        assert ask(api, "one " * 40)[-1]["stats"]["left_out"] == 0
        size = sum(len(m["content"].split()) for m in llama.asked()[-1]["messages"])
        llama.steer(pieces=["ok"], context=size + 20)
        end = ask(api, "two " * 40)[-1]
        assert end["status"] == "done" and end["stats"]["left_out"] == 2
        assert "The cat is Miro" in llama.asked()[-1]["messages"][1]["content"]


def test_a_chat_that_gets_full_is_summed_up_by_itself(orbit, data, llama):
    with server(orbit, data) as api:
        llama.use(api)
        api("/api/engine", {"context": 8192})
        for n in range(3):
            ask(api, f"Fact {n}", "short")
        assert not api("/api/history?conversation_id=short")[1]["running"]
        ask(api, "one " * 700, "long")
        assert not any(m["summary"] for m in history(api, "long")["messages"]), "one exchange is not worth it"
        events = ask(api, "two " * 1500, "long")
        assert events[-1]["status"] == "done"
        # Asked while it is still summing up: the question waits and is not refused.
        assert ask(api, "And now?", "long")[-1]["status"] == "done"
        assert [m["summary"] for m in history(api, "long")["messages"]] == [0, 0, 0, 0, 1, 0, 0]
        sent = [m["content"] for m in llama.asked()[-1]["messages"]]
        assert "<summary>" in sent[1] and not any("two two" in m for m in sent[2:])
        assert not history(api, "long")["running"], "it does not go round in circles"
