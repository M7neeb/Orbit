"""The live chat. An answer runs on its own, so closing the window does not end it; windows only watch."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from dataclasses import dataclass, field
from typing import AsyncIterator, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import engine, main as orbit, models

router = APIRouter()
RUNS: dict[str, "Run"] = {}
LEARNER: dict = {"task": None, "job": None}
MAX_ANSWER = 4096
MAX_ANSWER_THINKING = 8192
PING_S = 10
# Learning from a chat uses the model too, so it waits for a quiet moment.
LEARN_AFTER_S = 20
COLUMNS = (("status", "TEXT NOT NULL DEFAULT 'done'"), ("error", "TEXT"), ("stats", "TEXT"), ("thinking", "TEXT"), ("used", "TEXT"), ("learn", "INTEGER NOT NULL DEFAULT 0"))
SYSTEM = (
    "You are ORBIT, the personal assistant of the person you are talking to. You run on their own PC. "
    "Answer in the language they write in, clearly and to the point. Say so when you do not know something. "
    "Never claim you did something on the PC, in the calendar or anywhere else unless a tool result in this chat shows it."
)


def init(con: sqlite3.Connection) -> None:
    have = {row["name"] for row in con.execute("PRAGMA table_info(messages)")}
    for name, kind in COLUMNS:
        if name not in have:
            con.execute(f"ALTER TABLE messages ADD COLUMN {name} {kind}")
    # Answers that were being written when ORBIT ended.
    con.execute("UPDATE messages SET status='failed', error='ORBIT was closed while it was answering.', forgotten=0 WHERE status='running'")


@dataclass
class Run:
    conversation_id: str
    question: str
    user_id: int
    answer_id: int
    model: str
    think: bool
    replaces: Optional[int] = None
    device: Optional[int] = None
    text: str = ""
    thinking: str = ""
    stats: Optional[dict] = None
    used: list[dict] = field(default_factory=list)
    since: float = field(default_factory=time.monotonic)
    events: list[dict] = field(default_factory=list)
    changed: asyncio.Condition = field(default_factory=asyncio.Condition)
    over: bool = False
    # Set once the task can clean up after itself; stopping it any earlier would leave the chat hanging.
    started: asyncio.Event = field(default_factory=asyncio.Event)
    stopping: bool = False
    task: Optional[asyncio.Task] = None

    async def say(self, event: dict) -> None:
        async with self.changed:
            self.events.append(event)
            self.changed.notify_all()

    async def watch(self) -> AsyncIterator[str]:
        """Everything so far, then live. Several windows can watch the same answer."""
        seen = 0
        while True:
            async with self.changed:
                if seen == len(self.events) and not self.over:
                    try:
                        await asyncio.wait_for(self.changed.wait(), PING_S)
                    except asyncio.TimeoutError:
                        pass
                fresh, over = self.events[seen:], self.over
            seen += len(fresh)
            for event in fresh or ([] if over else [{"type": "ping"}]):
                if event["type"] == "start":
                    event = {**event, "elapsed": round(time.monotonic() - self.since, 1)}
                yield json.dumps(event, ensure_ascii=False) + "\n"
            if over and seen == len(self.events):
                return


def tokens(text: str) -> int:
    """A careful guess; German and code need about three characters per token."""
    return len(text) // 3 + 8


def fit(system: str, history: list[dict], room: int) -> list[dict]:
    """The newest messages that fit. The question itself is always kept."""
    kept, used = [history[-1]], tokens(system) + tokens(history[-1]["content"])
    for message in reversed(history[:-1]):
        used += tokens(message["content"])
        if used > room:
            break
        kept.insert(0, message)
    while len(kept) > 1 and kept[0]["role"] != "user":
        kept.pop(0)
    return kept


async def prepare(run: Run) -> tuple[str, list[dict]]:
    with orbit.db() as con:
        rows = con.execute("SELECT id,role,content FROM messages WHERE conversation_id=? AND forgotten=0 AND id<=? AND id IS NOT ? AND content!='' "
                           "ORDER BY id DESC LIMIT 200", (run.conversation_id, run.user_id, run.replaces)).fetchall()
        system = SYSTEM + "\n\n" + orbit.plan_context(con)
    used: list[str] = []
    known = await orbit.recall(run.question, run.conversation_id, used)
    if used:
        run.used = named(used)
        await run.say({"type": "used", "items": run.used})
    history = [{"role": r["role"], "content": r["content"]} for r in reversed(rows) if r["id"] != run.user_id]
    return system + ("\n\n" + known if known else ""), [*history, {"role": "user", "content": run.question}]


def named(ids: list[str]) -> list[dict]:
    with orbit.db() as con:
        found = []
        for key in ids:
            group, _, number = key.partition(":")
            row = con.execute("SELECT text AS title FROM memories WHERE id=?" if group == "facts" else "SELECT title FROM conversations WHERE id=?", (number,)).fetchone()
            if row:
                found.append({"id": key, "title": row["title"]})
    return found


async def answer(run: Run) -> None:
    if orbit.idle_run_active():
        await orbit.pause_dev("paused_user_back", orbit.USER_BACK_SUMMARY)
    await rest_learning()
    await run.say({"type": "searching"})
    system, history = await prepare(run)
    most = MAX_ANSWER_THINKING if run.think else MAX_ANSWER
    if orbit.MODEL_LOCK.locked():
        await run.say({"type": "waiting"})
    while True:
        context = models.context_size()
        history = fit(system, history, context - min(most, context // 4))
        try:
            async for event in orbit.model_events([{"role": "system", "content": system}, *history], think=run.think,
                                                  max_tokens=min(most, context // 4)):
                if event["type"] == "text":
                    run.text += event["text"]
                elif event["type"] == "thinking":
                    run.thinking += event["text"]
                elif event["type"] in ("stats", "done"):
                    run.stats = {**event["stats"], "model": run.model}
                    if event["type"] == "done":
                        run.stats["cut_off"] = event["reason"] == "length"
                        continue
                await run.say(event)
            return
        except engine.EngineError as exc:
            if exc.code != "too_long" or run.text:
                raise
            if len(history) == 1:
                raise engine.EngineError(f"This message is too long for the model. It can take about {context:,} tokens at once.", "too_long") from exc
            # The guess was off: go on with the newer half of the chat.
            history = history[(len(history) + 1) // 2:]


async def work(run: Run) -> None:
    status, error = "done", None
    try:
        run.started.set()
        await answer(run)
        if not run.text.strip():
            status, error = "failed", "The model gave an empty answer."
    except asyncio.CancelledError:
        status = "stopped"
    except engine.EngineError as exc:
        status, error = "failed", str(exc)
    except HTTPException as exc:
        status, error = "failed", str(exc.detail)
    except Exception as exc:
        orbit.log(f"Chat failed: {type(exc).__name__}: {exc}")
        status, error = "failed", f"Something went wrong inside ORBIT ({type(exc).__name__}). The log has the details."
    kept = finish(run, status, error)
    RUNS.pop(run.conversation_id, None)
    if status == "failed":
        orbit.log(f"Chat answer failed: {error}")
    await run.say({"type": "end", "status": status, "error": error, "stats": run.stats, "kept_old": not kept})
    async with run.changed:
        run.over = True
        run.changed.notify_all()
    if status == "done":
        orbit.spawn_background(orbit.index_memory())
        learn_soon()
        if run.device is not None and not orbit.phone_in_front(run.device):
            message = {"title": "ORBIT", "body": run.text[:140], "tag": "reply", "url": "/"}
            orbit.spawn_background(asyncio.to_thread(orbit.push_now, message, run.device))


def finish(run: Run, status: str, error: Optional[str]) -> bool:
    """Saves the answer. A retry that brought nothing leaves the old answer in place and returns False."""
    with orbit.db() as con:
        if run.replaces is not None:
            if not run.text.strip():
                con.execute("DELETE FROM messages WHERE id=?", (run.answer_id,))
                return False
            delete_messages(con, "id=?", (run.replaces,))
        learn = int(status == "done" and bool(orbit.settings.get("memory_auto", True)))
        con.execute("UPDATE messages SET content=?, status=?, error=?, stats=?, thinking=?, used=?, forgotten=0, learn=? WHERE id=?",
                    (run.text.strip(), status, error, json.dumps(run.stats) if run.stats else None, run.thinking or None, json.dumps(run.used, ensure_ascii=False) if run.used else None, learn, run.answer_id))
        con.execute("UPDATE conversations SET updated_at=? WHERE id=?", (orbit.now_iso(), run.conversation_id))
        if run.text.strip():
            try:
                con.execute("INSERT INTO messages_fts(conversation_id,role,content,created_at) VALUES(?,'assistant',?,?)",
                            (run.conversation_id, run.text.strip(), orbit.now_iso()))
            except sqlite3.OperationalError:
                pass
    return True


def delete_messages(con: sqlite3.Connection, where: str, values: tuple) -> None:
    rows = con.execute(f"SELECT id,conversation_id,role,content FROM messages WHERE {where}", values).fetchall()
    con.executemany("DELETE FROM message_vectors WHERE message_id=?", [(r["id"],) for r in rows])
    con.executemany("DELETE FROM messages WHERE id=?", [(r["id"],) for r in rows])
    try:
        con.executemany("DELETE FROM messages_fts WHERE conversation_id=? AND role=? AND content=?", [(r["conversation_id"], r["role"], r["content"]) for r in rows])
    except sqlite3.OperationalError:
        pass


# learning -----------------------------------------------------------------------------------------
def learn_soon() -> None:
    if LEARNER["task"] is None or LEARNER["task"].done():
        LEARNER["task"] = asyncio.create_task(learn_when_quiet())


async def rest_learning() -> None:
    """The user asks something: whatever is being learned stops and is done again later."""
    job = LEARNER["job"]
    if job is not None and not job.done():
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)


async def learn_when_quiet() -> None:
    while True:
        await asyncio.sleep(float(orbit.settings.get("learn_after_s", LEARN_AFTER_S)))
        if RUNS or orbit.MODEL_LOCK.locked():
            continue
        with orbit.db() as con:
            row = con.execute("SELECT id,conversation_id,content FROM messages WHERE learn=1 ORDER BY id LIMIT 1").fetchone()
            asked = row and con.execute("SELECT content FROM messages WHERE conversation_id=? AND role='user' AND id<? ORDER BY id DESC LIMIT 1",
                                        (row["conversation_id"], row["id"])).fetchone()
        if row is None:
            return
        if asked and orbit.settings.get("memory_auto", True):
            LEARNER["job"] = asyncio.create_task(orbit.learn(row["conversation_id"], asked["content"], row["content"]))
            try:
                await LEARNER["job"]
            except asyncio.CancelledError:
                if LEARNER["job"].cancelled() and not asyncio.current_task().cancelling():
                    continue
                raise
        with orbit.db() as con:
            con.execute("UPDATE messages SET learn=0 WHERE id=?", (row["id"],))


# routes -------------------------------------------------------------------------------------------
class StreamRequest(BaseModel):
    message: str = Field(default="", max_length=200_000)
    conversation_id: str = Field(default="main", min_length=1, max_length=100)
    think: Optional[bool] = None
    # The answer to write again, or the question that is replaced by this message.
    retry_of: Optional[int] = None
    edit_of: Optional[int] = None


def begin(body: StreamRequest, device: Optional[int]) -> Run:
    chat = body.conversation_id
    if chat in RUNS:
        raise HTTPException(status_code=409, detail="ORBIT is still answering in this chat.")
    model = orbit.chat_model()
    if not model:
        raise HTTPException(status_code=400, detail="Choose a model first, under Settings.")
    question = body.message.strip()
    with orbit.db() as con:
        if body.retry_of is not None:
            old = con.execute("SELECT id FROM messages WHERE id=? AND conversation_id=? AND role='assistant'", (body.retry_of, chat)).fetchone()
            newest = con.execute("SELECT MAX(id) FROM messages WHERE conversation_id=?", (chat,)).fetchone()[0]
            asked = con.execute("SELECT id,content FROM messages WHERE conversation_id=? AND role='user' AND id<? ORDER BY id DESC LIMIT 1", (chat, body.retry_of)).fetchone()
            if not old or not asked or newest != body.retry_of:
                raise HTTPException(status_code=409, detail="Only the last answer can be written again.")
            user_id, question = asked["id"], asked["content"]
        elif not question:
            raise HTTPException(status_code=400, detail="The message is empty.")
        elif body.edit_of is not None:
            if not con.execute("SELECT 1 FROM messages WHERE id=? AND conversation_id=? AND role='user'", (body.edit_of, chat)).fetchone():
                raise HTTPException(status_code=404, detail="This message does not exist any more.")
            delete_messages(con, "conversation_id=? AND id>=?", (chat, body.edit_of))
    if body.retry_of is None:
        user_id = orbit.save_message(chat, "user", question, model)
    with orbit.db() as con:
        # Hidden from memory and search until it is finished.
        answer_id = con.execute("INSERT INTO messages(conversation_id,role,content,model,created_at,forgotten,status) VALUES(?,'assistant','',?,?,1,'running')",
                                (chat, model, orbit.now_iso())).lastrowid
    think = bool(orbit.settings.get("think")) if body.think is None else body.think
    run = Run(chat, question, user_id, answer_id, model, think, replaces=body.retry_of, device=device)
    run.events.append({"type": "start", "conversation_id": chat, "user_id": user_id, "answer_id": answer_id, "question": question, "model": model,
                       "replaces": body.retry_of, "think": think})
    RUNS[chat] = run
    run.task = asyncio.create_task(work(run))
    return run


def live(run: Run) -> StreamingResponse:
    return StreamingResponse(run.watch(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/api/chat/stream")
async def chat_stream(body: StreamRequest, request: Request):
    device = request.state.device
    return live(begin(body, device["id"] if device is not None else None))


@router.get("/api/chat/stream/{conversation_id}")
async def chat_join(conversation_id: str):
    """For a window that opens while an answer is being written."""
    run = RUNS.get(conversation_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Nothing is being answered in this chat.")
    return live(run)


class StopRequest(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=100)


@router.post("/api/chat/stop")
async def chat_stop(body: StopRequest):
    run = RUNS.get(body.conversation_id)
    if run is None or run.task is None:
        return {"ok": True, "stopped": False}
    await run.started.wait()
    if not run.stopping:
        run.stopping = True
        run.task.cancel()
    async with run.changed:
        await asyncio.wait_for(run.changed.wait_for(lambda: run.over), 15)
    return {"ok": True, "stopped": True}


class Title(BaseModel):
    title: str = Field(min_length=1, max_length=120)


@router.put("/api/conversations/{conversation_id}")
async def conversation_rename(conversation_id: str, body: Title):
    title = " ".join(body.title.split())
    if not title:
        raise HTTPException(status_code=400, detail="The name is empty.")
    with orbit.db() as con:
        if not con.execute("UPDATE conversations SET title=? WHERE id=?", (title, conversation_id)).rowcount:
            raise HTTPException(status_code=404, detail="This chat does not exist any more.")
    return {"ok": True, "title": title}
