from __future__ import annotations

import asyncio
import base64
import importlib.util
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import AsyncIterator, Literal, Optional, Sequence
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import engine, guard, hardware, idle
from . import memory as mem
from . import calendars, desk, mail, mail_client, net, notify, pc, pc_driver, phone, push, secrets_store, skills, telegram, weather, web, webuntis
from . import planner as plan
from .workshop import Workshop


def plain(path: str | Path) -> Path:
    r"""The desktop app passes its folder as \\?\D:\ORBIT. People, git and comparisons need D:\ORBIT."""
    text = str(path)
    if text.startswith("\\\\?\\UNC\\"):
        return Path("\\\\" + text[8:])
    return Path(text.removeprefix("\\\\?\\"))


APP_DIR = plain(Path(__file__).resolve()).parents[1]
# The workshop's start probe runs a second ORBIT with its own data folder and settings.
ROOT = plain(os.environ.get("ORBIT_DATA_ROOT") or APP_DIR.parent)
CONFIG_PATH = plain(os.environ.get("ORBIT_CONFIG") or APP_DIR / "config" / "settings.json")
DB_PATH = ROOT / "Chats_und_Gedaechtnis" / "Datenbank" / "orbit.db"
FRONTEND = APP_DIR / "frontend"
UPDATE_COPIES = ROOT / "Backups_und_Versionen" / "Before updates"
OLLAMA_URL = "http://127.0.0.1:11434"
MODEL_LOCK = asyncio.Lock()  # One inference at a time, shared by chat and self-development.
BACKGROUND_TASKS: set[asyncio.Task] = set()
EXTENSION_ERRORS: list[str] = []
SCHEDULER: dict = {"task": None, "last": None}
BACKUP: dict = {"errors": {}, "retry_at": 0.0, "running": False, "before_update": None}
STOP_REASON = {"status": "stopped", "summary": "Stopped because you asked for it."}


DEFAULT_SETTINGS = {
    "app_name": "ORBIT", "ollama_url": OLLAMA_URL, "default_model": None, "advanced_model": None,
    "max_loaded_models": 1, "max_parallel_inference": 1,
    # Which program runs the model: "ollama", "llama" (llama.cpp, started by ORBIT) or "openai" (any other address).
    "connection": "ollama", "think": False, "llama_program": None, "llama_model": None, "llama_setups": {}, "model_folders": [],
    "openai_url": None, "openai_model": None,
    "num_ctx": "auto", "num_predict_chat": 4096,
    "num_predict_dev": 3072, "inference_timeout_s": 600, "auto_dev": True, "auto_dev_idle_min": 15, "dev_git_remote": None,
    "auto_update": True, "update_check": True, "memory_auto": True, "embed_model": mem.EMBED_MODEL, "backup_dir": None, "backup_cloud_dir": None,
    "reminders": True, "reminder_morning": "08:00", "event_lead_min": 15,
    "telegram_enabled": False, "telegram_chat_id": None, "telegram_user": None,
    "project_commands": {}, "pc_control": True, "pc_remote": True, "pc_full": False, "web_search": True, "weather_mode": "device",
    "mail_accounts": [], "mail_telegram": False,
}


def load_settings() -> dict:
    if not CONFIG_PATH.exists():
        # First start after installing from the setup .exe: the model is chosen later in the settings.
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(DEFAULT_SETTINGS, indent=2), encoding="utf-8")
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))


settings = load_settings()
OLLAMA_URL = settings.get("ollama_url", OLLAMA_URL).rstrip("/")

HARDWARE = hardware.detect()
CONTEXT_CHOICES = tuple(4096 * 2 ** n for n in range(9))  # up to a million
UNLOAD_TIMEOUT_S = 30
NUM_PREDICT_CHAT = int(settings.get("num_predict_chat", 4096))
NUM_PREDICT_DEV = int(settings.get("num_predict_dev", 3072))
VERSION = "1.0.0"
WORKSHOP = Workshop(ROOT, APP_DIR, settings.get("dev_git_remote"))

app = FastAPI(title="ORBIT", version=VERSION, description="A local assistant that can also work on itself, under control")
app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")


def context_size() -> int:
    """An explicit context window instead of Ollama's huge default; "auto" follows the graphics card."""
    value = settings.get("num_ctx", "auto")
    if isinstance(value, int) and value > 0:
        return value
    return hardware.recommended_context(HARDWARE)


def save_settings() -> None:
    # Write the whole file first, then swap it in: a crash mid-write must not destroy the settings.
    tmp = CONFIG_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CONFIG_PATH)


def own_models() -> set[str]:
    # Earlier choices count too: after switching the default, the old model may still be loaded for a while.
    current = {settings.get("default_model"), settings.get("advanced_model"), *settings.get("former_models", [])}
    return {m for m in current if m}


def remember_former(model: Optional[str]) -> None:
    if not model:
        return
    former = [m for m in settings.get("former_models", []) if m != model]
    settings["former_models"] = [model, *former][:10]


def dev_model() -> Optional[str]:
    """Self-development uses the stronger advanced model when one is set."""
    if models.kind() != "ollama":
        return chat_model()
    return settings.get("advanced_model") or settings.get("default_model")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def log(message: str) -> None:
    """Plain log in Protokolle/orbit.log, for troubleshooting."""
    try:
        path = ROOT / "Protokolle" / "orbit.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"{now_iso()}  {message}\n")
    except Exception:
        pass


@contextmanager
def db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    # IMMEDIATE: whoever wants to write waits for its turn at the start. Later on SQLite refuses at once instead of waiting.
    con = sqlite3.connect(DB_PATH, timeout=30, isolation_level="IMMEDIATE")
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys=ON")
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def copy_before_update() -> None:
    BACKUP["before_update"] = None
    try:
        written = mem.copy_before_update(DB_PATH, CONFIG_PATH, UPDATE_COPIES, VERSION)
        if written:
            log(f"Copied the database before this version changes it: {written}")
    except Exception as exc:
        # A full disk must not keep ORBIT from starting. The version is not noted then, so the next start tries again.
        BACKUP["before_update"] = f"{type(exc).__name__}: {exc}"[:300]
        log(f"No copy before the update: {BACKUP['before_update']}")


def init_db() -> None:
    with db() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, model TEXT, created_at TEXT NOT NULL, FOREIGN KEY(conversation_id) REFERENCES conversations(id))")
        con.execute("CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, id)")
        con.execute("CREATE TABLE IF NOT EXISTS dev_runs (id TEXT PRIMARY KEY, status TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT, cycles_completed INTEGER NOT NULL DEFAULT 0, summary TEXT, next_focus TEXT, stop_requested INTEGER NOT NULL DEFAULT 0, model_claimed_done INTEGER NOT NULL DEFAULT 0, last_error TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS dev_cycles (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, cycle_no INTEGER NOT NULL, status TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT, summary TEXT, changes_json TEXT, test_report TEXT, error TEXT, FOREIGN KEY(run_id) REFERENCES dev_runs(id))")
        # Columns added in 0.5.0; older databases get them here.
        for table, column, kind in (("dev_runs", "started_by", "TEXT"), ("dev_cycles", "commit_hash", "TEXT"), ("dev_cycles", "pushed", "INTEGER NOT NULL DEFAULT 0")):
            if column not in {row["name"] for row in con.execute(f"PRAGMA table_info({table})")}:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        mem.init(con)
        chat_stream.init(con)
        brain.init(con)
        if not BACKUP["before_update"]:
            mem.note_version(con, VERSION)
        brains.init(con)
        attach.init(con)
        project.init(con)
        models.init(con)
        plan.init(con)
        phone.init(con)
        push.init(con)
        con.execute("CREATE TABLE IF NOT EXISTS pc_pending (id TEXT PRIMARY KEY, action TEXT NOT NULL, origin TEXT NOT NULL, conversation_id TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL, used_at REAL)")
        con.execute("CREATE TABLE IF NOT EXISTS pc_log (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, origin TEXT NOT NULL, action TEXT NOT NULL, text TEXT NOT NULL, result TEXT NOT NULL)")
        desk.init(con)
        con.execute("CREATE TABLE IF NOT EXISTS web_log (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, origin TEXT NOT NULL, query TEXT NOT NULL, pages INTEGER NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS mail_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT NOT NULL, uid INTEGER NOT NULL, "
                    "message_id TEXT, in_reply_to TEXT, refs TEXT, from_name TEXT, from_addr TEXT, to_addrs TEXT, subject TEXT, date TEXT NOT NULL, "
                    "text TEXT, snippet TEXT, attachments TEXT, bulk INTEGER NOT NULL DEFAULT 0, seen INTEGER NOT NULL DEFAULT 0, "
                    "summarized INTEGER NOT NULL DEFAULT 0, fetched_at TEXT, UNIQUE(account, uid))")
        con.execute("CREATE INDEX IF NOT EXISTS idx_mail_date ON mail_messages(date)")
        con.execute("CREATE TABLE IF NOT EXISTS mail_sent (id INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT NOT NULL, to_addrs TEXT NOT NULL, "
                    "subject TEXT, text TEXT, message_id TEXT, at TEXT NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS mail_summaries (id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL UNIQUE, at TEXT NOT NULL, "
                    "text TEXT, count INTEGER, shown_at TEXT, snooze_until TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS asks (id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL, origin TEXT NOT NULL, "
                    "conversation_id TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL, used_at REAL, outcome TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS skills (name TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1, source TEXT NOT NULL, "
                    "extra TEXT NOT NULL DEFAULT '{}', consented TEXT NOT NULL, installed_at TEXT NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS skill_log (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, skill TEXT NOT NULL, "
                    "kind TEXT NOT NULL, what TEXT NOT NULL, result TEXT NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS untis_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, text TEXT NOT NULL, shown_at TEXT)")
        # A question from before a restart is not answered any more.
        con.execute("UPDATE pc_pending SET used_at=? WHERE used_at IS NULL", (time.time(),))
        con.execute("UPDATE asks SET used_at=?, outcome='closed' WHERE used_at IS NULL", (time.time(),))
        try:
            con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(conversation_id UNINDEXED, role UNINDEXED, content, created_at UNINDEXED)")
        except sqlite3.OperationalError:
            pass


def save_message(conversation_id: str, role: str, content: str, model: Optional[str] = None, *, forgotten: int = 0, ask: Optional[dict] = None) -> int:
    with db() as con:
        exists = con.execute("SELECT id FROM conversations WHERE id=?", (conversation_id,)).fetchone()
        if not exists:
            title = re.sub(r"\s+", " ", content).strip()[:70] or "New chat"
            con.execute("INSERT INTO conversations(id,title,created_at,updated_at) VALUES(?,?,?,?)", (conversation_id, title, now_iso(), now_iso()))
        message_id = con.execute("INSERT INTO messages(conversation_id,role,content,model,created_at,forgotten,asks) VALUES(?,?,?,?,?,?,?)",
                                 (conversation_id, role, content, model, now_iso(), int(forgotten), json.dumps([ask], ensure_ascii=False) if ask else None)).lastrowid
        con.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now_iso(), conversation_id))
        try:
            con.execute("INSERT INTO messages_fts(conversation_id,role,content,created_at) VALUES(?,?,?,?)", (conversation_id, role, content, now_iso()))
        except sqlite3.OperationalError:
            pass
    return message_id


async def ollama_get(path: str) -> dict:
    try:
        async with httpx.AsyncClient(timeout=15.0, verify=net.tls()) as client:
            response = await client.get(f"{OLLAMA_URL}{path}")
            response.raise_for_status()
            return response.json()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Ollama cannot be reached ({OLLAMA_URL}): {type(exc).__name__}: {exc}")


async def installed_models() -> list[dict]:
    data = await ollama_get("/api/tags")
    return data.get("models", [])


def is_embed_model(name: str) -> bool:
    wanted = str(settings.get("embed_model") or mem.EMBED_MODEL).split(":")[0]
    return str(name).split(":")[0] == wanted


async def loaded_models() -> list[dict]:
    data = await ollama_get("/api/ps")
    # The embedding model runs on the processor next to the chat model and never competes for VRAM.
    return [m for m in data.get("models", []) if not is_embed_model(m.get("name", ""))]


async def assert_single_model(model: str) -> None:
    active = await loaded_models()
    names = {str(item.get("name", "")) for item in active if item.get("name")}
    if len(names) > 1:
        raise HTTPException(status_code=409, detail=f"Stopped to be safe: Ollama reports several loaded models: {', '.join(sorted(names))}")
    if names and names != {model}:
        raise HTTPException(status_code=409, detail=f"Stopped to be safe: '{next(iter(names))}' is loaded, but ORBIT needs '{model}'. Unload the other model first.")


async def unload_model(name: str) -> None:
    try:
        async with httpx.AsyncClient(timeout=60.0, verify=net.tls()) as client:
            response = await client.post(f"{OLLAMA_URL}/api/generate", json={"model": name, "keep_alive": 0})
            response.raise_for_status()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"The model '{name}' could not be unloaded: {type(exc).__name__}: {exc}")


async def ensure_model(model: str) -> None:
    """Make sure no other model is loaded before a request.

    ORBIT unloads its own models (default, advanced and earlier choices) and only then switches.
    A model that another program loaded is never touched.
    """
    others = {str(m.get("name")) for m in await loaded_models() if m.get("name")} - {model}
    if not others:
        return
    foreign = others - own_models()
    if foreign:
        name = sorted(foreign)[0]
        raise HTTPException(status_code=409, detail=f"Another program has loaded the model '{name}'. ORBIT uses only one model at a time. End it with the command 'ollama stop {name}', or wait until Ollama unloads it.")
    started = time.monotonic()
    for name in sorted(others):
        await unload_model(name)
    while True:
        still = {str(m.get("name")) for m in await loaded_models()} & others
        if not still:
            break
        if time.monotonic() - started > UNLOAD_TIMEOUT_S:
            raise HTTPException(status_code=409, detail=f"The model was not changed: '{sorted(still)[0]}' is still loaded after {UNLOAD_TIMEOUT_S} seconds.")
        await asyncio.sleep(0.5)
    log(f"Model change: {', '.join(sorted(others))} unloaded after {time.monotonic() - started:.1f}s, now {model}")


def chat_model() -> Optional[str]:
    """The model that answers, whichever program runs it. None while nothing is chosen."""
    return models.name_of_choice()


ENGINE_STATUS = {"offline": 503, "refused": 502, "too_long": 413, "broken_off": 502, "timeout": 504}


async def model_events(messages: list[dict], *, model: Optional[str] = None, max_tokens: int = NUM_PREDICT_CHAT, temperature: float = 0.65,
                       think: Optional[bool] = False, tools: Optional[list[dict]] = None, json_mode: bool = False,
                       remember: bool = False) -> AsyncIterator[dict]:
    """The only way to the model. Everything in ORBIT that asks it shares MODEL_LOCK. `remember` keeps the
    beginning on disk for the next start; only for a run that asks nothing."""
    async with MODEL_LOCK:
        yield {"type": "loading"}
        async with models.ready(model) as target:
            own = models.server() if models.kind() == "llama" else None
            known = own is not None and await own.recall(models.beginning(messages, tools))
            async for event in engine.stream(target.connection, messages, model=target.model, context=target.context, max_tokens=max_tokens,
                                             temperature=temperature, think=think, tools=tools, json_mode=json_mode):
                yield event
            if own is not None and remember and not known:
                await own.remember(models.beginning(messages, tools))
            if target.connection.kind == "ollama":
                await assert_single_model(target.model)


async def ask_ollama(messages: list[dict], *, json_mode: bool = False, fail_if_busy: bool = False, model: Optional[str] = None,
                     num_predict: Optional[int] = None) -> str:
    """One whole answer as text, for everything that does not show it live."""
    if not (model or chat_model()):
        raise HTTPException(status_code=400, detail="No model is chosen yet. Pick one under Settings, Model.")
    if fail_if_busy and MODEL_LOCK.locked() and not MEMORY["learning"]:
        raise HTTPException(status_code=423, detail="ORBIT is working on itself and uses the model right now. Stop that first, or wait.")

    async def collect() -> str:
        parts, reason = [], ""
        async for event in model_events(messages, model=model, json_mode=json_mode, temperature=0.2 if json_mode else 0.65,
                                        max_tokens=num_predict or (NUM_PREDICT_DEV if json_mode else NUM_PREDICT_CHAT)):
            if event["type"] == "text":
                parts.append(event["text"])
            elif event["type"] == "done":
                reason = event["reason"]
        if reason == "length" and json_mode:
            raise HTTPException(status_code=502, detail="The model's answer was cut off because it got too long (no complete JSON).")
        return "".join(parts).strip()

    started = time.monotonic()
    try:
        # Waiting for the lock does not count; loading the model does not either, it has its own limit.
        text = await collect()
    except HTTPException as exc:
        log(f"Model error {exc.status_code}: {exc.detail}")
        raise
    except engine.EngineError as exc:
        log(f"Model error ({exc.code}): {exc}")
        raise HTTPException(status_code=ENGINE_STATUS[exc.code], detail=f"The model did not answer: {exc}")
    log(f"Inferenz ok: {len(text)} Zeichen in {time.monotonic() - started:.1f}s (json={json_mode})")
    return text


def check_last_change() -> Optional[dict]:
    """A start that gets this far means the last self-made change is fine; guard.py may have undone one."""
    guard.pending_path(ROOT).unlink(missing_ok=True)
    marker = guard.rolled_back_path(ROOT)
    if not marker.exists():
        return None
    info = json.loads(marker.read_text(encoding="utf-8"))
    marker.unlink()
    reason = "ORBIT did not start with this change. The version before it was put back."
    with db() as con:
        con.execute("UPDATE dev_cycles SET status='rolled_back', error=? WHERE run_id=? AND cycle_no=?", (reason, info.get("run_id"), info.get("cycle_no")))
        con.execute("UPDATE dev_runs SET status='paused_rolled_back', finished_at=?, summary=? WHERE id=?", (now_iso(), f"Cycle {info.get('cycle_no')} taken back: {reason}", info.get("run_id")))
    log(f"Own change from cycle {info.get('cycle_no')} taken back: {', '.join(info.get('restored', []))}")
    return info


async def revert_in_workshop(commit: str) -> None:
    from .self_development import mark_pushed
    try:
        await asyncio.to_thread(WORKSHOP.revert, commit, "ORBIT did not start with this change")
        pushed, _ = await asyncio.to_thread(WORKSHOP.push)
        if pushed:
            mark_pushed(DB_PATH)
    except Exception as exc:
        log(f"Taking it back in the workshop failed: {type(exc).__name__}: {exc}")


@app.on_event("startup")
async def startup() -> None:
    copy_before_update()
    init_db()
    rolled_back = check_last_change()
    if rolled_back and rolled_back.get("commit") and WORKSHOP.git_exe:
        spawn_background(revert_in_workshop(rolled_back["commit"]))
    # Recover an interrupted autonomous run after an intentional code-reload or restart.
    with db() as con:
        # A run still 'running' at startup was ended from outside (window closed, Stop_ORBIT, crash): do NOT resume it.
        con.execute("UPDATE dev_runs SET status='paused_after_restart', finished_at=?, last_error='ORBIT was closed while it was working on itself. Start it again to go on.' WHERE status='running'", (now_iso(),))
        # Only a restart that ORBIT triggered itself after a checked change ('restarting') resumes automatically.
        resume = con.execute("SELECT id FROM dev_runs WHERE status='restarting' AND stop_requested=0 ORDER BY started_at DESC LIMIT 1").fetchone()
        if resume:
            con.execute("UPDATE dev_runs SET status='running', finished_at=NULL WHERE id=?", (resume['id'],))
    load_extensions()
    if resume:
        spawn_dev_task(str(resume['id']))
    # Read before the first question needs them.
    spawn_background(asyncio.to_thread(net.tls))
    SCHEDULER["task"] = asyncio.create_task(idle_scheduler())
    spawn_background(reminder_sender())
    spawn_background(telegram_loop())
    spawn_background(mail_loop())
    spawn_background(calendar_loop())
    spawn_background(untis_loop())
    spawn_background(index_memory())
    chat_stream.learn_soon()


@app.on_event("shutdown")
async def shutdown() -> None:
    models.close()


OTHER_TASKS: set[asyncio.Task] = set()


def spawn_background(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    OTHER_TASKS.add(task)
    task.add_done_callback(OTHER_TASKS.discard)
    return task


def load_extensions() -> None:
    """Load only source extensions that have already passed the self-development checks."""
    ext_dir = APP_DIR / "backend" / "extensions"
    ext_dir.mkdir(parents=True, exist_ok=True)
    for path in sorted(ext_dir.glob("*.py")):
        if path.name.startswith("_"):
            continue
        # A broken extension must NEVER stop ORBIT from starting: skip it, log it, set it aside.
        try:
            spec = importlib.util.spec_from_file_location(f"orbit_extension_{path.stem}", path)
            if not spec or not spec.loader:
                continue
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            router = getattr(module, "router", None)
            if router is not None:
                app.include_router(router)
        except Exception as exc:
            EXTENSION_ERRORS.append(f"{path.name}: {type(exc).__name__}: {exc}"[:300])
            log(f"Extension {path.name} is broken, skipped and switched off: {type(exc).__name__}: {exc}")
            try:
                path.rename(path.with_suffix(".py.defekt"))
            except Exception:
                pass


@app.get("/")
async def home():
    # Never from the cache: after an update it names new files.
    return FileResponse(FRONTEND / "index.html", headers={"Cache-Control": "no-cache"})


# Phones -------------------------------------------------------------------------------------------
# What a phone may load before it is paired: the page itself and what the pairing screen needs.
OPEN_PATHS = {"/", "/next", "/manifest.webmanifest", "/sw.js", "/api/phone/me", "/api/phone/pair"}


@app.middleware("http")
async def phone_guard(request: Request, call_next):
    request.state.remote = phone.is_remote(request.headers.get("host", ""), request.headers)
    request.state.device = None
    if request.state.remote:
        with db() as con:
            request.state.device = phone.device_for(con, request.cookies.get(phone.COOKIE), local_now())
        path = request.url.path
        if request.state.device is None and path not in OPEN_PATHS and not path.startswith("/static/"):
            return JSONResponse({"detail": "Not paired"}, status_code=401)
    return await net.lighter(request, await call_next(request), request.state.remote)


def pc_only(request: Request) -> None:
    """Pairing and removing phones happens at the PC, never from a phone."""
    if request.state.remote:
        raise HTTPException(status_code=403, detail="This only works on the PC.")


@app.get("/api/phone")
async def phone_overview(request: Request):
    pc_only(request)
    with db() as con:
        found = {"devices": phone.devices(con), "pairing": phone.current_code(con, local_now())}
    return {**found, "tailscale": await asyncio.to_thread(phone.tailscale_state, request.scope["server"][1])}


@app.post("/api/phone/connect")
async def phone_connect(request: Request):
    """Turns on Tailscale's address for ORBIT and shows a fresh pairing code."""
    pc_only(request)
    state = await asyncio.to_thread(phone.tailscale_serve, request.scope["server"][1])
    with db() as con:
        phone.new_code(con, local_now())
        return {"tailscale": state, "pairing": phone.current_code(con, local_now())}


@app.get("/api/phone/qr.svg")
async def phone_qr(request: Request):
    pc_only(request)
    import segno
    url = (await asyncio.to_thread(phone.tailscale_state, request.scope["server"][1])).get("url")
    if not url:
        raise HTTPException(status_code=404, detail="Tailscale is not connected yet.")
    svg = io.BytesIO()
    segno.make(url, error="m").save(svg, kind="svg", scale=6, border=2, dark="#1d1f24", light="#ffffff")
    return Response(svg.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@app.post("/api/phone/code")
async def phone_code(request: Request):
    pc_only(request)
    with db() as con:
        phone.new_code(con, local_now())
        return phone.current_code(con, local_now())


class PairBody(BaseModel):
    code: str = Field(min_length=1, max_length=12)
    name: str = Field(default="", max_length=200)


@app.post("/api/phone/pair")
async def phone_pair(body: PairBody, request: Request):
    with db() as con:
        token = phone.pair(con, body.code, body.name, local_now())
        device = phone.device_for(con, token, local_now()) if token else None
    if not device:
        raise HTTPException(status_code=400, detail="The code is wrong or no longer valid.")
    response = JSONResponse({"name": device["name"]})
    response.set_cookie(phone.COOKIE, token, max_age=phone.COOKIE_DAYS * 86400, httponly=True, samesite="strict")
    return response


# device id -> (visible, monotonic time); the phone reports when ORBIT comes to the front or leaves it.
PHONE_FRONT: dict[int, tuple[bool, float]] = {}


def phone_in_front(device_id: int) -> bool:
    visible, at = PHONE_FRONT.get(device_id, (False, 0.0))
    return visible and time.monotonic() - at < 60


class PhoneActive(BaseModel):
    visible: bool


@app.post("/api/phone/active")
async def phone_active(body: PhoneActive, request: Request):
    if request.state.device is not None:
        PHONE_FRONT[request.state.device["id"]] = (body.visible, time.monotonic())
    return {"ok": True}


@app.get("/next")
async def next_page(request: Request):
    """Where these screens were tried out before they became the page above."""
    return RedirectResponse("/" + (f"?{request.url.query}" if request.url.query else ""))


@app.get("/manifest.webmanifest")
async def manifest():
    return FileResponse(FRONTEND / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
async def service_worker():
    # Served from the root so it may handle the whole app; never cached, so updates arrive.
    return FileResponse(FRONTEND / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/phone/me")
async def phone_me(request: Request):
    device = request.state.device
    return {"remote": request.state.remote, "paired": device is not None, "name": device["name"] if device else None}


@app.delete("/api/phone/devices/{device_id}")
async def phone_remove(device_id: int, request: Request):
    pc_only(request)
    with db() as con:
        if not phone.remove(con, device_id):
            raise HTTPException(status_code=404, detail="This phone does not exist.")
    return {"ok": True}


def gpu_share(loaded: dict) -> Optional[float]:
    size, vram = loaded.get("size"), loaded.get("size_vram")
    if not size or vram is None:
        return None
    return round(vram / size, 2)


async def find_problems() -> list[dict]:
    """What currently stops or slows ORBIT down, each with a concrete fix."""
    if models.kind() != "ollama":
        return await models.problems()
    try:
        await ollama_get("/api/version")
    except HTTPException:
        return [{"code": "ollama_offline", "level": "error", "text": "Ollama is not running.", "fix": "Start Ollama from the Start menu."}]
    if not chat_model():
        return [{"code": "no_model", "level": "error", "text": "No model is chosen yet.", "fix": "Choose one under Settings, Model."}]
    problems = []
    if not WORKSHOP.git_exe:
        problems.append({"code": "git_missing", "level": "warning", "text": "Git is missing, so ORBIT cannot improve itself.", "fix": "Install it from git-scm.com, then restart ORBIT."})
    names = {m.get("name") for m in await installed_models()}
    for key, label in (("default_model", "model"), ("advanced_model", "model for self-development")):
        wanted = settings.get(key)
        if wanted and wanted not in names:
            problems.append({"code": f"{key}_missing", "level": "error", "text": f"The chosen {label}, {wanted}, is not in Ollama any more.", "fix": f"Choose another one in the settings, or get it back with “ollama pull {wanted}”."})
    for item in await loaded_models():
        name = str(item.get("name"))
        if name not in own_models():
            problems.append({"code": "foreign_model", "level": "warning", "text": f"Another program is using the model {name}.", "fix": "ORBIT answers once that program is done with it."})
        share = gpu_share(item)
        if share is not None and share < 0.95:
            problems.append({"code": "model_on_cpu", "level": "warning", "text": f"Only {round(share * 100)}% of {name} fits on the graphics card, so it answers slowly.", "fix": "A smaller context size or a smaller model helps."})
    return problems


@app.get("/api/health")
async def health():
    result = {"app": "online", "version": VERSION, "ollama": "offline", "root": str(ROOT), "default_model": settings.get("default_model"), "advanced_model": settings.get("advanced_model"), "max_loaded_models": 1, "extension_errors": EXTENSION_ERRORS}
    try:
        result["problems"] = await find_problems()
    except HTTPException as exc:
        result["problems"] = [{"code": "check_failed", "level": "warning", "text": "ORBIT could not check Ollama.", "fix": str(exc.detail)}]
    if BACKUP["before_update"]:
        result["problems"].append({"code": "no_update_copy", "level": "warning", "text": "ORBIT could not copy your data before the update.",
                                   "fix": "Free some space on this drive and restart ORBIT. It then tries again."})
    if not any(p["code"] == "ollama_offline" for p in result["problems"]):
        result["ollama"] = "online"
    return result


@app.get("/api/models")
async def models_list():
    found = await installed_models()
    return {"models": [{"name": m.get("name"), "size": m.get("size")} for m in found], "default_model": settings.get("default_model")}


@app.get("/api/models/loaded")
async def models_loaded():
    found = await loaded_models()
    return {"models": [{"name": m.get("name"), "size": m.get("size")} for m in found]}


class ModelSelection(BaseModel):
    model: str = Field(min_length=1, max_length=200)


@app.post("/api/models/select")
async def select_model(body: ModelSelection):
    found = await installed_models()
    names = {m.get("name") for m in found}
    if body.model not in names:
        raise HTTPException(status_code=404, detail="This model is not installed in Ollama on this PC.")
    # No load check here: the switch happens safely on the next request (ensure_model).
    if settings.get("default_model") != body.model:
        remember_former(settings.get("default_model"))
    settings["default_model"] = body.model
    save_settings()
    return {"ok": True, "default_model": body.model}


class AdvancedSelection(BaseModel):
    model: Optional[str] = Field(default=None, max_length=200)


@app.post("/api/models/advanced")
async def select_advanced_model(body: AdvancedSelection):
    if body.model:
        names = {m.get("name") for m in await installed_models()}
        if body.model not in names:
            raise HTTPException(status_code=404, detail="This model is not installed in Ollama on this PC.")
        if body.model == settings.get("default_model"):
            raise HTTPException(status_code=400, detail="The extra model has to be a different one than the main model.")
    if settings.get("advanced_model") != (body.model or None):
        remember_former(settings.get("advanced_model"))
    settings["advanced_model"] = body.model or None
    save_settings()
    return {"ok": True, "advanced_model": settings["advanced_model"]}


class ContextSelection(BaseModel):
    num_ctx: str | int


@app.post("/api/settings/context")
async def select_context(body: ContextSelection):
    if body.num_ctx != "auto" and body.num_ctx not in CONTEXT_CHOICES:
        raise HTTPException(status_code=400, detail=f"Allowed are 'auto' or {', '.join(map(str, CONTEXT_CHOICES))}.")
    settings["num_ctx"] = body.num_ctx
    save_settings()
    return {"ok": True, "num_ctx": body.num_ctx, "effective": context_size()}


@app.get("/api/system")
async def system():
    result = {
        "hardware": HARDWARE,
        "num_ctx": settings.get("num_ctx", "auto"),
        "num_ctx_effective": context_size(),
        "num_ctx_recommended": hardware.recommended_context(HARDWARE),
        "context_choices": list(CONTEXT_CHOICES),
        "default_model": settings.get("default_model"),
        "advanced_model": settings.get("advanced_model"),
        "selfdev": selfdev_info(),
        "auto_update": bool(settings.get("auto_update", True)),
        "models": [],
        "loaded": [],
    }
    try:
        result["models"] = [{"name": m.get("name"), "size": m.get("size"), "fits_gpu": hardware.model_fits(m.get("size"), HARDWARE)} for m in await installed_models()]
        result["loaded"] = [{"name": m.get("name"), "gpu_share": gpu_share(m)} for m in await loaded_models()]
    except HTTPException:
        pass
    return result


def create_dev_run(started_by: str = "user") -> str:
    run_id = str(uuid.uuid4())
    with db() as con:
        active = con.execute("SELECT id FROM dev_runs WHERE status='running' LIMIT 1").fetchone()
        if active:
            return str(active["id"])
        resumable = con.execute("SELECT id FROM dev_runs WHERE status LIKE 'paused%' OR status='restarting' ORDER BY started_at DESC LIMIT 1").fetchone()
        if resumable:
            run_id = str(resumable["id"])
            con.execute("UPDATE dev_runs SET status='running',finished_at=NULL,stop_requested=0,last_error=NULL,started_by=? WHERE id=?", (started_by, run_id))
            return run_id
        con.execute("INSERT INTO dev_runs(id,status,started_at,summary,next_focus,started_by) VALUES(?,?,?,?,?,?)", (run_id, "running", now_iso(), "ORBIT started to work on itself.", "Read the development goals and begin with the most important open one.", started_by))
    return run_id


def require_git() -> None:
    if not WORKSHOP.git_exe:
        raise HTTPException(status_code=400, detail="Git is missing. Install it from git-scm.com, then restart ORBIT.")


async def ask_dev_model(messages: list[dict], *, json_mode: bool = False, fail_if_busy: bool = False) -> str:
    return await ask_ollama(messages, json_mode=json_mode, fail_if_busy=fail_if_busy, model=dev_model())


async def _run_dev_and_restart(run_id: str, step_limit: Optional[int] = None) -> None:
    from .self_development import run_self_development
    try:
        while True:
            result = await run_self_development(run_id, ROOT, APP_DIR, DB_PATH, ask_dev_model, step_limit, workshop=WORKSHOP)
            log(f"Development run {run_id}: {result.get('status')}")
            if result.get("restart_required"):
                if result.get("pending"):
                    pending = guard.pending_path(ROOT)
                    pending.parent.mkdir(parents=True, exist_ok=True)
                    pending.write_text(json.dumps(result["pending"]), encoding="utf-8")
                with db() as con:
                    con.execute("UPDATE dev_runs SET status='restarting' WHERE id=? AND stop_requested=0", (run_id,))
                flag = ROOT / "Zwischenspeicher" / "ORBIT_RESTART.flag"
                flag.parent.mkdir(parents=True, exist_ok=True)
                flag.write_text("A tested change to the ORBIT backend was taken over. ORBIT restarts and goes on.\n", encoding="utf-8")
                await asyncio.sleep(2)
                models.close()
                os._exit(0)  # The launcher relaunches the server; startup resumes this same run.
            if result.get("status") == "paused_cycle_limit":
                # The cycle limit is a checkpoint, not a stop: continue the same run automatically.
                with db() as con:
                    con.execute("UPDATE dev_runs SET status='running',finished_at=NULL,last_error=NULL WHERE id=?", (run_id,))
                await asyncio.sleep(0.25)
                continue
            return
    except asyncio.CancelledError:
        # /api/dev/stop and the idle scheduler also cancel a model request that is still running.
        reason = dict(STOP_REASON)
        STOP_REASON.update(status="stopped", summary="Stopped because you asked for it.")
        with db() as con:
            con.execute("UPDATE dev_runs SET status=?, finished_at=?, summary=? WHERE id=?", (reason["status"], now_iso(), reason["summary"], run_id))
        log(f"Development run {run_id}: {reason['status']}")
        raise
    except Exception as exc:  # nie still sterben
        with db() as con:
            con.execute("UPDATE dev_runs SET status='error', finished_at=?, last_error=? WHERE id=?", (now_iso(), f"{type(exc).__name__}: {exc}"[:2000], run_id))
        log(f"Development run {run_id} failed: {type(exc).__name__}: {exc}")


def dev_task_alive() -> bool:
    return any(not task.done() for task in BACKGROUND_TASKS)


def spawn_dev_task(run_id: str, step_limit: Optional[int] = None) -> None:
    task = asyncio.create_task(_run_dev_and_restart(run_id, step_limit))
    BACKGROUND_TASKS.add(task)
    task.add_done_callback(BACKGROUND_TASKS.discard)


def active_run() -> Optional[sqlite3.Row]:
    if not dev_task_alive():
        return None
    with db() as con:
        return con.execute("SELECT * FROM dev_runs WHERE status='running' ORDER BY started_at DESC LIMIT 1").fetchone()


def idle_run_active() -> bool:
    run = active_run()
    return bool(run and run["started_by"] == "idle")


async def pause_dev(status: str, summary: str) -> None:
    STOP_REASON.update(status=status, summary=summary)
    tasks = [task for task in BACKGROUND_TASKS if not task.done()]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


USER_BACK_SUMMARY = "Paused because you are back at the PC. ORBIT goes on when the PC is idle again."


async def auto_dev_ready() -> bool:
    if not chat_model() or not WORKSHOP.git_exe:
        return False
    try:
        if any(str(m.get("name")) not in own_models() for m in await loaded_models()):
            return False  # another program uses the graphics card
    except HTTPException:
        return False  # Ollama is not running
    since = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat()
    with db() as con:
        failed = con.execute("SELECT 1 FROM dev_runs WHERE status IN ('paused_errors','paused_rolled_back','error','paused_model_error') AND finished_at>=? LIMIT 1", (since,)).fetchone()
    return not failed


async def scheduler_step() -> Optional[str]:
    state = idle.idle_state()
    idle_minutes = int(settings.get("auto_dev_idle_min", 15))
    enabled = bool(settings.get("auto_dev", True))
    by_idle = idle_run_active()
    could_start = enabled and not dev_task_alive() and state["idle_s"] is not None and state["idle_s"] >= idle_minutes * 60 and not state["busy"]
    action = idle.decide(idle_s=state["idle_s"], busy=state["busy"], enabled=enabled, idle_minutes=idle_minutes,
                         idle_run_active=by_idle, other_run_active=dev_task_alive() and not by_idle,
                         ready=await auto_dev_ready() if could_start else False)
    SCHEDULER["last"] = {**state, "action": action, "at": now_iso()}
    if action == "start":
        run_id = create_dev_run("idle")
        spawn_dev_task(run_id)
        log(f"PC idle for {round(state['idle_s'] / 60)} min: development run {run_id} started")
    elif action == "stop":
        await pause_dev("paused_user_back", USER_BACK_SUMMARY)
    return action


async def idle_scheduler() -> None:
    while True:
        await asyncio.sleep(max(1, int(settings.get("auto_dev_check_s", 30))))
        try:
            await scheduler_step()
        except Exception as exc:  # the scheduler must keep running
            log(f"Checking whether the PC is idle failed: {type(exc).__name__}: {exc}")
        try:
            await asyncio.to_thread(brain.record_if_new_day)
        except Exception as exc:
            log(f"Counting the brain failed: {type(exc).__name__}: {exc}")
        try:
            await models.rest_when_unused()
        except Exception as exc:
            log(f"Stopping the unused model failed: {type(exc).__name__}: {exc}")
        try:
            await backup_step()
        except Exception as exc:
            log(f"Backup failed: {type(exc).__name__}: {exc}")


# memory -------------------------------------------------------------------------------------------
MEMORY = {"embed_ok": None, "checked": 0.0, "learning": False, "pull": None, "index_lock": None}


def embed_model() -> str:
    return str(settings.get("embed_model") or mem.EMBED_MODEL)


async def embed(texts: list[str]) -> Optional[list[list[float]]]:
    """Vectors for the texts, or None when the embedding model is not there (word matching then)."""
    if not texts:
        return []
    if MEMORY["embed_ok"] is False and time.monotonic() - MEMORY["checked"] < 60:
        return None
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0), verify=net.tls()) as client:
            response = await client.post(f"{OLLAMA_URL}/api/embed", json={
                "model": embed_model(), "input": texts, "keep_alive": "10m", "options": {"num_gpu": 0}})
        if response.status_code >= 400:
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:200]}")
        vectors = response.json().get("embeddings") or []
        if len(vectors) != len(texts):
            raise RuntimeError(f"{len(vectors)} vectors for {len(texts)} texts")
    except Exception as exc:
        if MEMORY["embed_ok"] is not False:
            log(f"Search by meaning is not available ({embed_model()}): {type(exc).__name__}: {exc}")
        MEMORY.update(embed_ok=False, checked=time.monotonic())
        return None
    MEMORY["embed_ok"] = True
    return vectors


async def embed_one(text: str) -> Optional[list[float]]:
    vectors = await embed([text])
    return vectors[0] if vectors else None


def scored_memories(con, query: str, vector: Optional[list[float]]) -> list[tuple[float, sqlite3.Row]]:
    rows = con.execute("SELECT id,text,source,conversation_id,created_at,updated_at,vector,vector_model FROM memories ORDER BY updated_at DESC").fetchall()
    model = embed_model()
    return [(mem.score(query, r["text"], vector, r["vector"] if r["vector_model"] == model else None), r) for r in rows]


async def store_fact(text: str, source: str, conversation_id: Optional[str] = None) -> dict:
    text = re.sub(r"\s+", " ", text).strip()[:500]
    vector = await embed_one(text)
    blob = mem.pack(vector) if vector is not None else None
    with db() as con:
        same = None
        if vector is not None:
            best = max(scored_memories(con, text, vector), key=lambda pair: pair[0], default=None)
            if best and best[1]["vector"] and best[0] >= mem.SAME_FACT:
                same = best[1]["id"]
        if same is None:
            row = con.execute("SELECT id FROM memories WHERE lower(text)=lower(?)", (text,)).fetchone()
            same = row["id"] if row else None
        if same is not None:
            # The newer wording wins: "Exam on the 12th" followed by "Exam moved to the 14th".
            con.execute("UPDATE memories SET text=?,updated_at=?,vector=?,vector_model=? WHERE id=?",
                        (text, now_iso(), blob, embed_model() if blob else None, same))
            return {"id": same, "text": text, "updated": True}
        cur = con.execute("INSERT INTO memories(text,source,conversation_id,created_at,updated_at,vector,vector_model) VALUES(?,?,?,?,?,?,?)",
                          (text, source, conversation_id, now_iso(), now_iso(), blob, embed_model() if blob else None))
        return {"id": cur.lastrowid, "text": text, "updated": False}


def scored_messages(con, query: str, vector: Optional[list[float]], *, exclude: Optional[str] = None) -> list[tuple[float, sqlite3.Row]]:
    """Old chat messages ranked by meaning (needs vectors) or, without vectors, by words."""
    if vector is not None:
        rows = con.execute("SELECT m.id,m.conversation_id,m.role,m.content,m.created_at,m.brains,v.vector FROM message_vectors v "
                           "JOIN messages m ON m.id=v.message_id WHERE m.forgotten=0 AND v.vector_model=? AND m.conversation_id IS NOT ?",
                           (embed_model(), exclude)).fetchall()
        return list(zip(mem.similarities(vector, [r["vector"] for r in rows]), rows))
    rows = con.execute("SELECT id,conversation_id,role,content,created_at,brains FROM messages WHERE forgotten=0 AND conversation_id IS NOT ? "
                       "ORDER BY id DESC LIMIT 5000", (exclude,)).fetchall()
    return [(mem.word_score(query, r["content"]), r) for r in rows]


def recall(message: str, vector: Optional[list[float]], conversation_id: str, used: Optional[list[str]] = None, may_see: frozenset[int] = frozenset()) -> str:
    """What ORBIT knows that fits this message, as text for the system prompt. used collects which facts and chats it took.
    An old answer made from a brain comes back only where that brain may be seen (may_see)."""
    with db() as con:
        facts = scored_memories(con, message, vector)
        if len(facts) > mem.ALL_FACTS_UP_TO:
            facts = sorted((f for f in facts if f[0] >= mem.FACT_MATCH), key=lambda f: f[0], reverse=True)[:12]
        old = []
        if vector is not None:
            old = sorted((m for m in scored_messages(con, message, vector, exclude=conversation_id)
                          if m[0] >= mem.MESSAGE_MATCH and may_see.issuperset(json.loads(m[1]["brains"] or "[]"))),
                         key=lambda m: m[0], reverse=True)[:3]
    if used is not None:
        used += dict.fromkeys([f"facts:{r['id']}" for _, r in facts] + [f"chats:{r['conversation_id']}" for _, r in old])
    parts = []
    if facts:
        parts.append("What you know about the user (from earlier chats, use it only when it fits):\n"
                     + "\n".join(f"- {r['text']}" for _, r in facts))
    if old:
        who = {"user": "User", "assistant": "ORBIT"}
        parts.append("Parts of earlier chats that fit:\n"
                     + "\n".join(f"- [{r['created_at'][:10]}] {who.get(r['role'], r['role'])}: {r['content'][:400]}" for _, r in old))
    return "\n\n".join(parts)


async def forget(what: str) -> tuple[list[str], int]:
    """Delete matching facts and keep matching chat messages from coming back. Returns (facts, messages)."""
    vector = await embed_one(what)
    # It may be learning the very thing right now.
    await chat_stream.rest_learning()
    with db() as con:
        # Meaning catches other wordings; all words present catches the rest. Forgetting too much beats too little.
        model = embed_model()
        gone = [r for _, r in scored_memories(con, what, None) if mem.word_score(what, r["text"]) == 1.0
                or (vector is not None and r["vector"] and r["vector_model"] == model
                    and mem.similarities(vector, [r["vector"]])[0] >= mem.FORGET_MATCH)]
        con.executemany("DELETE FROM memories WHERE id=?", [(r["id"],) for r in gone])
        hits = {r["id"] for s, r in scored_messages(con, what, None) if s == 1.0}
        if vector is not None:
            hits |= {r["id"] for s, r in scored_messages(con, what, vector) if s >= mem.FORGET_MATCH}
        con.executemany("UPDATE messages SET forgotten=1 WHERE id=?", [(i,) for i in hits])
        chat_stream.drop_summaries(con, list(hits))
        con.executemany("DELETE FROM message_vectors WHERE message_id=?", [(i,) for i in hits])
    return [r["text"] for r in gone], len(hits)


async def learn(conversation_id: str, user_text: str, answer: str) -> None:
    """After an answer: let the model pick out what is worth keeping."""
    MEMORY["learning"] = True
    try:
        reply = await ask_ollama([{"role": "system", "content": mem.LEARN_PROMPT},
                                  {"role": "user", "content": f"User: {user_text[:3000]}\n\nORBIT: {answer[:2000]}"}],
                                 json_mode=True, fail_if_busy=True)
    except HTTPException as exc:
        log(f"Memory: nothing learned ({exc.detail})")
        return
    finally:
        MEMORY["learning"] = False
    for fact in mem.parse_facts(reply):
        await store_fact(fact, "auto", conversation_id)
    spawn_background(index_memory())


async def index_memory() -> None:
    """Give old messages and facts their vectors, a few hundred at a time."""
    lock = MEMORY["index_lock"] = MEMORY["index_lock"] or asyncio.Lock()
    if lock.locked():
        return
    async with lock:
        model = embed_model()
        for _ in range(16):
            with db() as con:
                rows = con.execute("SELECT m.id,m.content FROM messages m LEFT JOIN message_vectors v ON v.message_id=m.id "
                                   "WHERE m.forgotten=0 AND (v.message_id IS NULL OR v.vector_model!=?) ORDER BY m.id DESC LIMIT 32", (model,)).fetchall()
                facts = con.execute("SELECT id,text FROM memories WHERE vector IS NULL OR vector_model IS NOT ? LIMIT 32", (model,)).fetchall()
            if not rows and not facts:
                return
            vectors = await embed([r["content"][:2000] for r in rows] + [f["text"] for f in facts])
            if vectors is None:
                return
            with db() as con:
                con.executemany("INSERT OR REPLACE INTO message_vectors(message_id,vector,vector_model) VALUES(?,?,?)",
                                [(r["id"], mem.pack(v), model) for r, v in zip(rows, vectors)])
                con.executemany("UPDATE memories SET vector=?,vector_model=? WHERE id=?",
                                [(mem.pack(v), model, f["id"]) for f, v in zip(facts, vectors[len(rows):])])
            await asyncio.sleep(0)


def backup_folders() -> list[str]:
    return [f for f in (settings.get("backup_dir"), settings.get("backup_cloud_dir")) if f]


async def backup_step(force: bool = False) -> list[str]:
    """Once a day into every backup folder; a folder that failed (drive unplugged) is tried again hourly."""
    if BACKUP["running"] or (not force and time.monotonic() < BACKUP["retry_at"]):
        return []
    today = datetime.now().date().isoformat()
    done = settings.setdefault("last_backups", {})
    due = [f for f in backup_folders() if force or done.get(f) != today]
    if not due:
        return []
    BACKUP["running"] = True
    written = []
    try:
        for folder in due:
            try:
                target = await asyncio.to_thread(mem.backup, DB_PATH, Path(folder))
            except Exception as exc:
                BACKUP["errors"][folder] = f"{type(exc).__name__}: {exc}"[:300]
                continue
            BACKUP["errors"].pop(folder, None)
            done[folder] = today
            written.append(str(target))
    finally:
        BACKUP["running"] = False
    BACKUP["retry_at"] = time.monotonic() + 3600 if BACKUP["errors"] else 0.0
    save_settings()
    if written:
        log(f"Backup written: {', '.join(written)}")
    return written


@app.get("/api/history")
async def history(conversation_id: str = "main", limit: int = 100):
    limit = max(1, min(int(limit), 500))
    with db() as con:
        rows = con.execute("SELECT id,role,content,model,created_at,status,error,stats,thinking,used,steps,asks,sources,summary FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?", (conversation_id, limit)).fetchall()
        messages = [chat_stream.public(con, r) for r in reversed(rows)]
    running = conversation_id in chat_stream.RUNS
    for m in messages:
        if m["status"] == "running" and not running:
            m.update(status="failed", error=chat_stream.NOT_SAVED)
    with db() as con:
        return {"messages": messages, "running": running, "sees": brains.sees(con, conversation_id), "web": chat_stream.web_on(con, conversation_id), "project": (project.of(con, conversation_id) or {}).get("id"), "model": models.shown(models.of_chat(con, conversation_id))}


@app.get("/api/conversations")
async def conversations():
    with db() as con:
        rows = con.execute("SELECT id,title,created_at,updated_at FROM conversations ORDER BY updated_at DESC LIMIT 2000").fetchall()
    return {"conversations": [{**dict(r), "running": r["id"] in chat_stream.RUNS} for r in rows], "model": models.name_of_choice(), "think": bool(settings.get("think")), "web": bool(settings.get("web_search", True))}


def memory_public(row) -> dict:
    return {k: row[k] for k in ("id", "text", "source", "conversation_id", "created_at", "updated_at")}


@app.get("/api/memory")
async def memory_list():
    with db() as con:
        rows = con.execute("SELECT id,text,source,conversation_id,created_at,updated_at FROM memories ORDER BY updated_at DESC").fetchall()
        hidden = con.execute("SELECT COUNT(*) FROM messages WHERE forgotten=1").fetchone()[0]
        missing = con.execute("SELECT COUNT(*) FROM messages m LEFT JOIN message_vectors v ON v.message_id=m.id "
                              "WHERE m.forgotten=0 AND (v.message_id IS NULL OR v.vector_model!=?)", (embed_model(),)).fetchone()[0]
    if MEMORY["embed_ok"] is None:
        await embed(["ORBIT"])
    return {"memories": [memory_public(r) for r in rows], "auto": bool(settings.get("memory_auto", True)),
            "meaning_search": bool(MEMORY["embed_ok"]), "embed_model": embed_model(), "setup": MEMORY["pull"],
            "messages_hidden": hidden, "messages_waiting": missing}


class MemoryText(BaseModel):
    text: str = Field(min_length=2, max_length=500)


@app.post("/api/memory")
async def memory_add(body: MemoryText):
    return await store_fact(body.text, "user")


@app.put("/api/memory/{memory_id}")
async def memory_edit(memory_id: int, body: MemoryText):
    text = re.sub(r"\s+", " ", body.text).strip()
    vector = await embed_one(text)
    with db() as con:
        cur = con.execute("UPDATE memories SET text=?,updated_at=?,vector=?,vector_model=? WHERE id=?",
                          (text, now_iso(), mem.pack(vector) if vector else None, embed_model() if vector else None, memory_id))
        if not cur.rowcount:
            raise HTTPException(status_code=404, detail="This entry no longer exists.")
    return {"id": memory_id, "text": text}


@app.delete("/api/memory/{memory_id}")
async def memory_delete(memory_id: int):
    with db() as con:
        if not con.execute("DELETE FROM memories WHERE id=?", (memory_id,)).rowcount:
            raise HTTPException(status_code=404, detail="This entry no longer exists.")
    return {"ok": True}


class ForgetAll(BaseModel):
    confirm: str


@app.post("/api/memory/forget-all")
async def memory_forget_all(body: ForgetAll):
    if body.confirm.strip().upper() != "FORGET EVERYTHING":
        raise HTTPException(status_code=400, detail="To be safe, type FORGET EVERYTHING.")
    with db() as con:
        count = con.execute("DELETE FROM memories").rowcount
    log(f"Memory emptied ({count} entries)")
    return {"ok": True, "deleted": count}


class MemorySettings(BaseModel):
    auto: bool


@app.post("/api/settings/memory")
async def memory_settings(body: MemorySettings):
    settings["memory_auto"] = body.auto
    save_settings()
    return {"ok": True, "auto": body.auto}


@app.get("/api/memory/search")
async def memory_search(q: str = ""):
    q = q.strip()
    if not q:
        return {"memories": [], "messages": [], "mode": "none"}
    vector = await embed_one(q)
    floor = mem.FACT_MATCH if vector is not None else 0.5
    with db() as con:
        facts = sorted((f for f in scored_memories(con, q, vector) if f[0] >= floor), key=lambda f: f[0], reverse=True)[:20]
        near = {r["id"]: (sc, r) for sc, r in scored_messages(con, q, vector) if sc >= (0.45 if vector is not None else 0.5)}
        if vector is not None:
            # A message that has every word is a hit, also when its meaning was not read in yet.
            near |= {r["id"]: (sc, r) for sc, r in scored_messages(con, q, None) if sc == 1}
        messages = sorted(near.values(), key=lambda m: (m[0], m[1]["id"]), reverse=True)[:30]
    return {"mode": "meaning" if vector is not None else "words",
            "memories": [{**memory_public(r), "score": round(sc, 3)} for sc, r in facts],
            "messages": [{"conversation_id": r["conversation_id"], "role": r["role"], "content": r["content"][:600],
                          "created_at": r["created_at"], "score": round(sc, 3)} for sc, r in messages]}


async def pull_embed_model() -> None:
    MEMORY["pull"] = "running"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(3600.0, connect=10.0), verify=net.tls()) as client:
            response = await client.post(f"{OLLAMA_URL}/api/pull", json={"model": embed_model(), "stream": False})
        if response.status_code >= 400:
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:200]}")
    except Exception as exc:
        MEMORY["pull"] = f"Error: {type(exc).__name__}: {exc}"[:300]
        return
    MEMORY.update(pull="done", embed_ok=None)
    log(f"Search by meaning set up ({embed_model()})")
    await index_memory()


@app.post("/api/memory/setup")
async def memory_setup():
    if MEMORY["pull"] != "running":
        spawn_background(pull_embed_model())
    return {"ok": True, "setup": "running"}


@app.delete("/api/conversations/{conversation_id}")
async def conversation_delete(conversation_id: str):
    if conversation_id in chat_stream.RUNS:
        await chat_stream.chat_stop(chat_stream.StopRequest(conversation_id=conversation_id))
    with db() as con:
        ids = [r["id"] for r in con.execute("SELECT id FROM messages WHERE conversation_id=?", (conversation_id,))]
        if not ids and not con.execute("SELECT 1 FROM conversations WHERE id=?", (conversation_id,)).fetchone():
            raise HTTPException(status_code=404, detail="This chat does not exist.")
        con.executemany("DELETE FROM message_vectors WHERE message_id=?", [(i,) for i in ids])
        try:
            con.execute("DELETE FROM messages_fts WHERE conversation_id=?", (conversation_id,))
        except sqlite3.OperationalError:
            pass
        attach.drop(con, "message_id IN (SELECT id FROM messages WHERE conversation_id=?)", (conversation_id,))
        con.execute("DELETE FROM messages WHERE conversation_id=?", (conversation_id,))
        con.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))
        # Facts learned in that chat stay: they are listed (and deletable) on their own.
        con.execute("UPDATE memories SET conversation_id=NULL WHERE conversation_id=?", (conversation_id,))
    return {"ok": True, "deleted_messages": len(ids)}


@app.get("/api/backup")
async def backup_status():
    folders = [{"path": f, "last": settings.get("last_backups", {}).get(f), "error": BACKUP["errors"].get(f),
                "files": mem.backups(Path(f))} for f in backup_folders()]
    return {"backup_dir": settings.get("backup_dir"), "backup_cloud_dir": settings.get("backup_cloud_dir"), "folders": folders,
            "before_updates": str(UPDATE_COPIES) if mem.update_copies(UPDATE_COPIES) else None}


class BackupSettings(BaseModel):
    backup_dir: Optional[str] = None
    backup_cloud_dir: Optional[str] = None


def check_backup_folder(raw: Optional[str]) -> Optional[str]:
    if not raw or not raw.strip():
        return None
    folder = Path(os.path.expandvars(raw.strip().strip('"'))).expanduser()
    if not folder.is_absolute():
        raise HTTPException(status_code=400, detail=f"Enter the whole path, for example D:\\ORBIT backup (not “{raw}”).")
    try:
        inside = folder.resolve().is_relative_to(ROOT.resolve())
    except OSError:
        inside = False
    if inside:
        raise HTTPException(status_code=400, detail="The backup has to be outside of ORBIT's own folder, best on another drive.")
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"The folder {folder} cannot be created: {exc}")
    return str(folder)


@app.post("/api/settings/backup")
async def backup_settings(body: BackupSettings):
    settings["backup_dir"] = check_backup_folder(body.backup_dir)
    settings["backup_cloud_dir"] = check_backup_folder(body.backup_cloud_dir)
    save_settings()
    written = await backup_step()
    return {"ok": True, "backup_dir": settings["backup_dir"], "backup_cloud_dir": settings["backup_cloud_dir"], "written": written}


@app.post("/api/backup/now")
async def backup_now():
    if not backup_folders():
        raise HTTPException(status_code=400, detail="Choose a folder for the backup first.")
    written = await backup_step(force=True)
    if not written:
        raise HTTPException(status_code=500, detail="The backup failed: " + "; ".join(BACKUP["errors"].values()))
    return {"ok": True, "written": written}


# planner ------------------------------------------------------------------------------------------
DATE_RE = r"^\d{4}-\d{2}-\d{2}$"
TIME_RE = r"^([01]\d|2[0-3]):[0-5]\d$"


def local_now() -> datetime:
    return datetime.now().replace(second=0, microsecond=0)


def morning() -> str:
    value = str(settings.get("reminder_morning") or "08:00")
    return value if re.fullmatch(TIME_RE, value) else "08:00"


def event_lead() -> int:
    return int(settings.get("event_lead_min", plan.EVENT_LEAD_MIN))


def check_date(value: Optional[str]) -> Optional[str]:
    if value in (None, ""):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"This date is not valid: {value}") from None


def project_id_for(con, name: Optional[str], *, create: bool = True) -> tuple[Optional[int], bool]:
    """Find a project by name (any case); make it if it does not exist yet."""
    if not name:
        return None, False
    row = con.execute("SELECT id FROM plan_projects WHERE name=? COLLATE NOCASE", (name,)).fetchone()
    if row:
        return row["id"], False
    rows = con.execute("SELECT id,name FROM plan_projects WHERE archived_at IS NULL").fetchall()
    close = plan.best_match(rows, name, "name")
    if close:
        return close["id"], False
    if not create:
        return None, False
    stamp = now_iso()
    cur = con.execute("INSERT INTO plan_projects(name,created_at,updated_at) VALUES(?,?,?)", (name[:80], stamp, stamp))
    return cur.lastrowid, True


def check_project(con, project_id: Optional[int]) -> Optional[int]:
    if project_id is None:
        return None
    if not con.execute("SELECT 1 FROM plan_projects WHERE id=?", (project_id,)).fetchone():
        raise HTTPException(status_code=404, detail="This project does not exist.")
    return project_id


def add_task(con, title: str, *, project_id=None, due_date=None, due_time=None, remind_at=None, source="user") -> int:
    stamp = now_iso()
    cur = con.execute("INSERT INTO plan_tasks(title,project_id,due_date,due_time,remind_at,source,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                      (title, project_id, due_date, due_time if due_date else None, remind_at, source, stamp, stamp))
    return cur.lastrowid


def add_event(con, title: str, day: str, *, time_=None, place="", remind_before=None, source="user") -> int:
    stamp = now_iso()
    cur = con.execute("INSERT INTO plan_events(title,date,time,place,remind_before,source,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                      (title, day, time_, place or "", remind_before, source, stamp, stamp))
    return cur.lastrowid


def add_note(con, body: str, *, title: str = "", project_id=None, key: Optional[str] = None) -> int:
    stamp = now_iso()
    if not key:  # with a key it is still being written, and its first line may be half a word
        title = title or plan.first_words(body)[:60]
    cur = con.execute("INSERT INTO plan_notes(title,body,project_id,created_at,updated_at,key) VALUES(?,?,?,?,?,?)", (title, body, project_id, stamp, stamp, key))
    return cur.lastrowid


def plan_snapshot(con, since: Optional[str] = None) -> dict:
    since = min(since or "9", (local_now() - timedelta(days=30)).date().isoformat())
    projects = [dict(r) for r in con.execute(
        "SELECT p.*, (SELECT COUNT(*) FROM plan_tasks t WHERE t.project_id=p.id AND t.done_at IS NULL) AS open_tasks, "
        "(SELECT COUNT(*) FROM plan_notes n WHERE n.project_id=p.id) AS notes FROM plan_projects p ORDER BY p.archived_at IS NOT NULL, p.name COLLATE NOCASE")]
    tasks = [dict(r) for r in con.execute(
        "SELECT * FROM plan_tasks WHERE done_at IS NULL OR done_at>=? ORDER BY done_at IS NOT NULL, due_date IS NULL, due_date, due_time, id", (since,))]
    cals = {c["id"]: c for c in calendar_list()}
    events = [event_public(r, cals) for r in con.execute("SELECT * FROM plan_events WHERE date>=? ORDER BY date, time IS NOT NULL, time, id", (since,))]
    notes = [dict(r) for r in con.execute("SELECT * FROM plan_notes ORDER BY updated_at DESC")]
    return {"projects": projects, "tasks": tasks, "events": events, "notes": notes, "today": local_now().date().isoformat()}


@app.get("/api/plan")
async def plan_all(since: Optional[str] = None):
    since = check_date(since)
    with db() as con:
        return plan_snapshot(con, since)


class TaskBody(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    project_id: Optional[int] = None
    due_date: Optional[str] = None
    due_time: Optional[str] = Field(default=None, pattern=TIME_RE)
    done: Optional[bool] = None


@app.post("/api/plan/tasks")
async def plan_task_add(body: TaskBody):
    if not body.title:
        raise HTTPException(status_code=400, detail="The task needs a title.")
    with db() as con:
        task_id = add_task(con, body.title.strip(), project_id=check_project(con, body.project_id), due_date=check_date(body.due_date), due_time=body.due_time)
        return dict(con.execute("SELECT * FROM plan_tasks WHERE id=?", (task_id,)).fetchone())


@app.put("/api/plan/tasks/{task_id}")
async def plan_task_edit(task_id: int, body: TaskBody):
    fields = body.model_fields_set
    with db() as con:
        row = con.execute("SELECT * FROM plan_tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="This task does not exist.")
        new = dict(row)
        if "title" in fields and body.title:
            new["title"] = body.title.strip()
        if "project_id" in fields:
            new["project_id"] = check_project(con, body.project_id)
        if "due_date" in fields:
            new["due_date"] = check_date(body.due_date)
        if "due_time" in fields:
            new["due_time"] = body.due_time
        if not new["due_date"]:
            new["due_time"] = None
        if (new["due_date"], new["due_time"]) != (row["due_date"], row["due_time"]):
            # A new date means a new reminder.
            new.update(remind_at=None, snooze_until=None, reminded_at=None)
        if "done" in fields:
            new["done_at"] = (row["done_at"] or now_iso()) if body.done else None
        con.execute("UPDATE plan_tasks SET title=?,project_id=?,due_date=?,due_time=?,remind_at=?,snooze_until=?,reminded_at=?,done_at=?,updated_at=? WHERE id=?",
                    (new["title"], new["project_id"], new["due_date"], new["due_time"], new["remind_at"], new["snooze_until"], new["reminded_at"], new["done_at"], now_iso(), task_id))
        return dict(con.execute("SELECT * FROM plan_tasks WHERE id=?", (task_id,)).fetchone())


@app.delete("/api/plan/tasks/{task_id}")
async def plan_task_delete(task_id: int):
    with db() as con:
        if not con.execute("DELETE FROM plan_tasks WHERE id=?", (task_id,)).rowcount:
            raise HTTPException(status_code=404, detail="This task does not exist.")
    return {"ok": True}


class EventBody(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    date: Optional[str] = None
    time: Optional[str] = Field(default=None, pattern=TIME_RE)
    place: Optional[str] = Field(default=None, max_length=80)
    remind_before: Optional[int] = Field(default=None, ge=0, le=60 * 24 * 14)


@app.post("/api/plan/events")
async def plan_event_add(body: EventBody):
    if not body.title or not body.date:
        raise HTTPException(status_code=400, detail="An appointment needs a title and a date.")
    event_id, where = await create_event(body.title.strip(), check_date(body.date), body.time, (body.place or "").strip())
    with db() as con:
        if body.remind_before is not None:
            con.execute("UPDATE plan_events SET remind_before=? WHERE id=? AND calendar IS NULL", (body.remind_before, event_id))
        out = event_public(con.execute("SELECT * FROM plan_events WHERE id=?", (event_id,)).fetchone(), {c["id"]: c for c in calendar_list()})
    return {**out, **cal_down_note(where)}


@app.put("/api/plan/events/{event_id}")
async def plan_event_edit(event_id: int, body: EventBody):
    fields = body.model_fields_set
    with db() as con:
        row = con.execute("SELECT * FROM plan_events WHERE id=?", (event_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="This appointment does not exist.")
        if row["calendar"] is not None:
            refusal = outside_refusal(row)
            if refusal:
                raise HTTPException(status_code=409, detail=refusal)
        new = dict(row)
        if "title" in fields and body.title:
            new["title"] = body.title.strip()
        if "date" in fields and body.date:
            new["date"] = check_date(body.date)
        if "time" in fields:
            new["time"] = body.time
        if "place" in fields:
            new["place"] = (body.place or "").strip()
        if "remind_before" in fields:
            new["remind_before"] = body.remind_before
        if (new["date"], new["time"], new["remind_before"]) != (row["date"], row["time"], row["remind_before"]):
            new.update(snooze_until=None, reminded_at=None)
        if row["calendar"] is not None:
            con.commit()
            try:
                await change_outside_event(row, new["date"], new["time"], title=new["title"], place=new["place"])
            except calendars.CalendarError as exc:
                raise HTTPException(status_code=502, detail=f"Not changed: {exc}") from None
            return event_public(con.execute("SELECT * FROM plan_events WHERE id=?", (event_id,)).fetchone(), {c["id"]: c for c in calendar_list()})
        con.execute("UPDATE plan_events SET title=?,date=?,time=?,place=?,remind_before=?,snooze_until=?,reminded_at=?,updated_at=? WHERE id=?",
                    (new["title"], new["date"], new["time"], new["place"], new["remind_before"], new["snooze_until"], new["reminded_at"], now_iso(), event_id))
        return dict(con.execute("SELECT * FROM plan_events WHERE id=?", (event_id,)).fetchone())


@app.delete("/api/plan/events/{event_id}")
async def plan_event_delete(event_id: int, request: Request, sure: bool = False):
    with db() as con:
        row = con.execute("SELECT * FROM plan_events WHERE id=?", (event_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="This appointment does not exist.")
        if row["calendar"] is None:
            con.execute("DELETE FROM plan_events WHERE id=?", (event_id,))
            return {"ok": True}
    refusal = outside_refusal(row)
    if refusal:
        raise HTTPException(status_code=409, detail=refusal)
    if sure:  # the screen has asked, and said that the other devices lose it too
        done = await delete_outside_event({"event_id": event_id}, True)
        with db() as con:
            if con.execute("SELECT 1 FROM plan_events WHERE id=?", (event_id,)).fetchone():
                raise HTTPException(status_code=502, detail=done["response"])
        return {"ok": True}
    # Deleting from iCloud also deletes it on the iPhone: ask first.
    asked = delete_ask(row, origin_of(request), "main")
    raise HTTPException(status_code=409, detail={"message": asked["response"], "ask": asked["ask"]})


class NoteBody(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    body: Optional[str] = Field(default=None, max_length=100_000)
    project_id: Optional[int] = None
    key: Optional[str] = Field(default=None, min_length=8, max_length=40)
    seen: Optional[str] = Field(default=None, max_length=40)  # updated_at of the version that was changed


@app.post("/api/plan/notes")
async def plan_note_add(body: NoteBody):
    with db() as con:
        known = con.execute("SELECT * FROM plan_notes WHERE key=?", (body.key,)).fetchone() if body.key else None
        if known:
            return dict(known)
        note_id = add_note(con, body.body or "", title=(body.title or "").strip(), project_id=check_project(con, body.project_id), key=body.key)
        return dict(con.execute("SELECT * FROM plan_notes WHERE id=?", (note_id,)).fetchone())


@app.put("/api/plan/notes/{note_id}")
async def plan_note_edit(note_id: int, body: NoteBody):
    fields = body.model_fields_set
    with db() as con:
        row = con.execute("SELECT * FROM plan_notes WHERE id=?", (note_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="This note does not exist.")
        new = dict(row)
        if "title" in fields:
            new["title"] = (body.title or "").strip()
        if "body" in fields:
            new["body"] = body.body or ""
        if "project_id" in fields:
            new["project_id"] = check_project(con, body.project_id)
        if all(new[k] == row[k] for k in ("title", "body", "project_id")):
            return dict(row)
        if body.seen and body.seen != row["updated_at"]:
            raise HTTPException(status_code=409, detail="This note was changed somewhere else in the meantime.")
        con.execute("UPDATE plan_notes SET title=?,body=?,project_id=?,updated_at=? WHERE id=?", (new["title"], new["body"], new["project_id"], now_iso(), note_id))
        return dict(con.execute("SELECT * FROM plan_notes WHERE id=?", (note_id,)).fetchone())


@app.delete("/api/plan/notes/{note_id}")
async def plan_note_delete(note_id: int):
    with db() as con:
        if not con.execute("DELETE FROM plan_notes WHERE id=?", (note_id,)).rowcount:
            raise HTTPException(status_code=404, detail="This note does not exist.")
    return {"ok": True}


class ProjectBody(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    description: Optional[str] = Field(default=None, max_length=5000)
    due_date: Optional[str] = None
    archived: Optional[bool] = None


@app.post("/api/plan/projects")
async def plan_project_add(body: ProjectBody):
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="The project needs a name.")
    with db() as con:
        if con.execute("SELECT 1 FROM plan_projects WHERE name=? COLLATE NOCASE", (name,)).fetchone():
            raise HTTPException(status_code=409, detail=f"There is already a project “{name}”.")
        stamp = now_iso()
        cur = con.execute("INSERT INTO plan_projects(name,description,due_date,created_at,updated_at) VALUES(?,?,?,?,?)",
                          (name, body.description or "", check_date(body.due_date), stamp, stamp))
        return dict(con.execute("SELECT * FROM plan_projects WHERE id=?", (cur.lastrowid,)).fetchone())


@app.put("/api/plan/projects/{project_id}")
async def plan_project_edit(project_id: int, body: ProjectBody):
    fields = body.model_fields_set
    with db() as con:
        row = con.execute("SELECT * FROM plan_projects WHERE id=?", (project_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="This project does not exist.")
        new = dict(row)
        if "name" in fields and body.name and body.name.strip():
            name = body.name.strip()
            if con.execute("SELECT 1 FROM plan_projects WHERE name=? COLLATE NOCASE AND id<>?", (name, project_id)).fetchone():
                raise HTTPException(status_code=409, detail=f"There is already a project “{name}”.")
            new["name"] = name
        if "description" in fields:
            new["description"] = body.description or ""
        if "due_date" in fields:
            new["due_date"] = check_date(body.due_date)
        if "archived" in fields:
            new["archived_at"] = (row["archived_at"] or now_iso()) if body.archived else None
        con.execute("UPDATE plan_projects SET name=?,description=?,due_date=?,archived_at=?,updated_at=? WHERE id=?",
                    (new["name"], new["description"], new["due_date"], new["archived_at"], now_iso(), project_id))
        return dict(con.execute("SELECT * FROM plan_projects WHERE id=?", (project_id,)).fetchone())


@app.delete("/api/plan/projects/{project_id}")
async def plan_project_delete(project_id: int):
    """The project goes; its tasks and notes stay, without a project."""
    with db() as con:
        con.execute("UPDATE plan_tasks SET project_id=NULL WHERE project_id=?", (project_id,))
        con.execute("UPDATE plan_notes SET project_id=NULL WHERE project_id=?", (project_id,))
        if not con.execute("DELETE FROM plan_projects WHERE id=?", (project_id,)).rowcount:
            raise HTTPException(status_code=404, detail="This project does not exist.")
    return {"ok": True}


class QuickBody(BaseModel):
    kind: Literal["task", "event"]
    text: str = Field(min_length=1, max_length=300)
    project_id: Optional[int] = None
    default_date: Optional[str] = Field(default=None, pattern=DATE_RE)


@app.post("/api/plan/quick")
async def plan_quick(body: QuickBody):
    """The quick field in the panels reads dates the same way the chat does: "Essay by Friday 3 pm"."""
    now = local_now()
    project, text = plan.take_project(body.text)
    picked = check_date(body.default_date) if body.kind == "event" else None
    day, clock, rest = plan.parse_when(text, now, date.fromisoformat(picked) if picked else None)
    title = plan.clean_title(rest) or plan.clean_title(body.text)
    with db() as con:
        project_id = check_project(con, body.project_id) if body.project_id is not None else project_id_for(con, project)[0]
        if body.kind == "event":
            day = day.isoformat() if day else picked or now.date().isoformat()
            con.commit()
            item_id, where = await create_event(title, day, clock)
            return {"kind": "event", **cal_down_note(where), **event_public(con.execute("SELECT * FROM plan_events WHERE id=?", (item_id,)).fetchone(),
                                                     {c["id"]: c for c in calendar_list()})}
        item_id = add_task(con, title, project_id=project_id, due_date=day.isoformat() if day else None, due_time=clock)
        return {"kind": "task", **dict(con.execute("SELECT * FROM plan_tasks WHERE id=?", (item_id,)).fetchone())}


class ImportBody(BaseModel):
    tasks: list[dict] = Field(default_factory=list, max_length=2000)
    events: list[dict] = Field(default_factory=list, max_length=2000)


@app.post("/api/plan/import")
async def plan_import(body: ImportBody):
    """Tasks and appointments that older versions kept in the browser only. Importing twice adds nothing."""
    added = {"tasks": 0, "events": 0}
    now = local_now()
    with db() as con:
        for item in body.tasks:
            title = str(item.get("t") or "").strip()[:200]
            if not title or con.execute("SELECT 1 FROM plan_tasks WHERE title=? AND source='import'", (title,)).fetchone():
                continue
            task_id = add_task(con, title, source="import")
            if item.get("d"):
                con.execute("UPDATE plan_tasks SET done_at=? WHERE id=?", (now_iso(), task_id))
            added["tasks"] += 1
        for item in body.events:
            title, day = str(item.get("t") or "").strip()[:200], str(item.get("d") or "")
            clock = str(item.get("h") or "") or None
            if not title or not re.fullmatch(DATE_RE, day) or (clock and not re.fullmatch(TIME_RE, clock)):
                continue
            if con.execute("SELECT 1 FROM plan_events WHERE title=? AND date=? AND source='import'", (title, day)).fetchone():
                continue
            event_id = add_event(con, title, day, time_=clock, place=str(item.get("p") or "")[:80], source="import")
            if day < now.date().isoformat():
                plan.mark_reminded(con, "event", event_id, now)  # never remind about the past
            added["events"] += 1
    if any(added.values()):
        log(f"Planner: took over {added['tasks']} tasks and {added['events']} appointments from the browser")
    return {"ok": True, "added": added}


# reminders: the desktop app asks every half minute and shows Windows notifications
@app.get("/api/reminders/due")
async def reminders_due():
    if not settings.get("reminders", True):
        return {"due": [], "missed": [], "quiet": False, "enabled": False}
    with db() as con:
        found = plan.due_reminders(con, local_now(), morning(), event_lead())
    found["due"] = found["due"] + mail_due() + untis_due()
    # While a game or video runs fullscreen, the app waits.
    return {**found, "quiet": bool(idle.idle_state().get("busy")), "enabled": True}


class ReminderItem(BaseModel):
    kind: Literal["task", "event", "mail", "untis"]
    id: int


class ReminderShown(BaseModel):
    items: list[ReminderItem] = Field(max_length=500)


@app.post("/api/reminders/shown")
async def reminders_shown(body: ReminderShown):
    now = local_now()
    with db() as con:
        for item in body.items:
            if item.kind == "mail":
                con.execute("UPDATE mail_summaries SET shown_at=? WHERE id=?", (now.isoformat(), item.id))
            elif item.kind == "untis":
                con.execute("UPDATE untis_notes SET shown_at=COALESCE(shown_at,?) WHERE id=?", (now.isoformat(), item.id))
            else:
                plan.mark_reminded(con, item.kind, item.id, now)
    return {"ok": True}


def close_reminder(kind: str, item_id: int) -> None:
    """Done from any channel: the task is done and no channel reminds of it again."""
    with db() as con:
        if kind == "mail":
            con.execute("UPDATE mail_summaries SET shown_at=COALESCE(shown_at,?) WHERE id=?", (now_iso(), item_id))
            return
        if kind == "untis":
            con.execute("UPDATE untis_notes SET shown_at=COALESCE(shown_at,?) WHERE id=?", (now_iso(), item_id))
            return
        if kind == "task":
            con.execute("UPDATE plan_tasks SET done_at=COALESCE(done_at,?),updated_at=? WHERE id=?", (now_iso(), now_iso(), item_id))
        plan.close_everywhere(con, kind, item_id, local_now(), morning(), event_lead())


def snooze_reminder(kind: str, item_id: int, minutes: int = 60) -> None:
    if kind == "untis":
        # A timetable change is news for today; later it is old news.
        close_reminder(kind, item_id)
        return
    with db() as con:
        if kind == "mail":
            until = (local_now() + timedelta(minutes=minutes)).replace(microsecond=0).isoformat()
            con.execute("UPDATE mail_summaries SET snooze_until=? WHERE id=?", (until, item_id))
            return
        plan.snooze(con, kind, item_id, local_now() + timedelta(minutes=minutes))


@app.post("/api/reminders/done")
async def reminders_done(body: ReminderItem):
    close_reminder(body.kind, body.id)
    return {"ok": True}


def push_folder() -> Path:
    return DB_PATH.parent


def push_now(message: dict, device_id: Optional[int] = None) -> int:
    with db() as con:
        return push.send(con, push_folder(), message, device_id, log=log)


def send_push(con, message: dict) -> bool:
    payload = {k: v for k, v in message.items() if k != "items"}
    return push.send(con, push_folder(), payload, log=log) > 0


def reminder_channels(con) -> dict:
    """The channels that can deliver right now."""
    channels = {}
    if push.has_subscribers(con):
        channels["push"] = send_push
    if telegram_ready():
        channels["telegram"] = send_telegram
    return channels


def send_reminders() -> None:
    if not settings.get("reminders", True):
        return
    with db() as con:
        notify.tick(con, local_now(), morning(), event_lead(), reminder_channels(con))


async def reminder_sender() -> None:
    while True:
        try:
            await asyncio.to_thread(send_reminders)
            await mail_summary_step()
        except Exception as exc:
            log(f"Sending reminders failed: {type(exc).__name__}: {exc}")
        await asyncio.sleep(30)


# Telegram
TELEGRAM = {"code": None, "wrong": 0, "problem": None, "token": None}
TELEGRAM_WAKE = asyncio.Event()
TELEGRAM_TRIES = 5
TELEGRAM_LINKED = "Connected. Write to me here like in the chat on the PC. Reminders come here from now on, too."
TELEGRAM_FAILED = "That did not work just now. Try again in a moment."


def telegram_token() -> Optional[str]:
    # Read once from the credential manager; it can be slow and is asked often.
    if TELEGRAM["token"] is None:
        try:
            TELEGRAM["token"] = secrets_store.get(telegram.TOKEN_NAME) or ""
        except Exception as exc:
            log(f"Telegram key cannot be read: {type(exc).__name__}")
            return None
    return TELEGRAM["token"] or None


def telegram_ready() -> bool:
    return bool(settings.get("telegram_enabled")) and settings.get("telegram_chat_id") is not None and bool(telegram_token())


def telegram_code() -> str:
    if not TELEGRAM["code"]:
        TELEGRAM["code"], TELEGRAM["wrong"] = telegram.new_code(), 0
    return TELEGRAM["code"]


def telegram_unlink() -> None:
    settings.update(telegram_chat_id=None, telegram_user=None)
    TELEGRAM["code"] = None
    telegram_code()


def telegram_send(text: str, markup: Optional[dict] = None) -> None:
    for part in telegram.split_text(text):
        body = {"chat_id": settings["telegram_chat_id"], "text": part}
        if markup:
            body["reply_markup"] = markup
        telegram.call(telegram_token() or "", "sendMessage", body)


def send_telegram(con, message: dict) -> bool:
    text, markup = telegram.reminder_message(message)
    try:
        telegram_send(text, markup)
        return True
    except telegram.TelegramError as exc:
        log(f"Reminder to Telegram failed: {exc}")
        return False


async def telegram_act(action: tuple) -> None:
    kind = action[0]
    if kind == "link":
        settings.update(telegram_chat_id=action[1], telegram_user=action[2])
        TELEGRAM["code"] = None
        save_settings()
        await asyncio.to_thread(telegram_send, TELEGRAM_LINKED)
    elif kind == "wrong_code":
        TELEGRAM["wrong"] += 1
        if TELEGRAM["wrong"] >= TELEGRAM_TRIES:
            # Someone is guessing: the code on the PC changes, so the guesses so far are worth nothing.
            TELEGRAM["code"] = None
            telegram_code()
    elif kind == "chat":
        token = telegram_token() or ""
        chat_id = settings["telegram_chat_id"]
        try:
            await asyncio.to_thread(telegram.call, token, "sendChatAction", {"chat_id": chat_id, "action": "typing"})
        except telegram.TelegramError:
            pass
        await telegram_answer(action[1][:20000])
    elif kind in ("pc_confirm", "pc_open", "pc_stop"):
        await telegram_pc_button(action)
    elif kind == "ask":
        await telegram_ask_button(action)
    elif kind in ("done", "snooze"):
        _, item_kind, item_id, query_id, message_id = action
        if kind == "done":
            await asyncio.to_thread(close_reminder, item_kind, item_id)
        else:
            await asyncio.to_thread(snooze_reminder, item_kind, item_id, 60)
        token = telegram_token() or ""
        chat_id = settings["telegram_chat_id"]
        await asyncio.to_thread(telegram.call, token, "editMessageReplyMarkup",
                                {"chat_id": chat_id, "message_id": message_id, "reply_markup": {"inline_keyboard": []}})
        await asyncio.to_thread(telegram.call, token, "answerCallbackQuery",
                                {"callback_query_id": query_id, "text": "Done" if kind == "done" else "Comes back in an hour"})
    elif kind == "ack":
        await asyncio.to_thread(telegram.call, telegram_token() or "", "answerCallbackQuery", {"callback_query_id": action[1]})


async def telegram_answer(message: str) -> None:
    """The same chat as in the app, sent when it is done. Every question gets its own message with buttons."""
    try:
        while busy := chat_stream.RUNS.get("main"):
            async with busy.changed:
                await busy.changed.wait_for(lambda: busy.over)
        run = chat_stream.begin(chat_stream.StreamRequest(message=message, conversation_id="main"), None, "telegram")
        async with run.changed:
            await run.changed.wait_for(lambda: run.over)
        end = run.events[-1]
        text = run.text.strip()
        if end["status"] != "done":
            text = f"{text}\n\n{end['error'] or 'The answer was stopped.'}".strip()
        replies = [{"response": s.get("label", ""), "pc": s} for s in run.steps if s.get("image") or s.get("files")]
        if run.turn and run.turn.sources and text:
            text += "\n\nSources:\n" + "\n".join(f"{n}. {s['title']}: {s['url']}" for n, s in enumerate(run.turn.sources, 1))
        if text:
            replies.append({"response": text})
        for ask in run.turn.asks if run.turn else ():
            if ask["kind"] == "pc":
                replies.append({"response": ask["text"], "pc": {"confirm": ask}})
            elif ask["kind"] == "mail":
                draft = ask["draft"]
                replies.append({"response": f"To: {draft['to']}\nSubject: {draft['subject']}\n\n{draft['text']}", "ask": ask})
            else:
                replies.append({"response": ask.get("text") or "Go ahead?", "ask": ask})
    except HTTPException as exc:
        replies = [{"response": str(exc.detail)}]
    except Exception as exc:
        log(f"Telegram message not answered: {type(exc).__name__}: {exc}")
        replies = [{"response": TELEGRAM_FAILED}]
    for reply in replies:
        await asyncio.to_thread(telegram_reply, reply)


def telegram_reply(reply: dict) -> None:
    """A chat reply in Telegram: the screenshot as a photo, PC questions and found files with buttons."""
    pc_extra = reply.get("pc") or {}
    if pc_extra.get("image"):
        path = ROOT / "Screenshots" / pc_extra["image"].rsplit("/", 1)[-1]
        with path.open("rb") as picture:
            telegram.call(telegram_token() or "", "sendPhoto", {"chat_id": settings["telegram_chat_id"], "caption": reply["response"][:1000]},
                          60, files={"photo": (path.name, picture, "image/png")})
        return
    telegram_send(reply["response"], telegram.ask_markup(reply.get("ask")) or telegram.pc_markup(pc_extra))


async def telegram_pc_button(action: tuple) -> None:
    kind, token, chat_id = action[0], telegram_token() or "", settings["telegram_chat_id"]
    query_id = action[3] if kind != "pc_stop" else action[1]
    message_id = action[4] if kind == "pc_confirm" else action[2] if kind == "pc_stop" else None
    if message_id is not None:
        # The question is answered, whatever comes of it: its buttons go.
        await asyncio.to_thread(telegram.call, token, "editMessageReplyMarkup",
                                {"chat_id": chat_id, "message_id": message_id, "reply_markup": {"inline_keyboard": []}})
    await asyncio.to_thread(telegram.call, token, "answerCallbackQuery", {"callback_query_id": query_id})
    try:
        if kind == "pc_confirm":
            reply = await pc_confirm(action[1], action[2], "telegram")
        elif kind == "pc_open":
            reply = await pc_open_found("telegram", action[1], action[2])
        else:
            reply = await pc_cancel("telegram")
    except HTTPException as exc:
        reply = {"response": exc.detail}
    await asyncio.to_thread(telegram_reply, reply)


async def telegram_ask_button(action: tuple) -> None:
    _, ask_id, yes, query_id, message_id = action
    token, chat_id = telegram_token() or "", settings["telegram_chat_id"]
    await asyncio.to_thread(telegram.call, token, "editMessageReplyMarkup",
                            {"chat_id": chat_id, "message_id": message_id, "reply_markup": {"inline_keyboard": []}})
    await asyncio.to_thread(telegram.call, token, "answerCallbackQuery", {"callback_query_id": query_id})
    try:
        reply = await ask_answer(ask_id, yes, "telegram")
    except HTTPException as exc:
        yes, reply = False, {"response": exc.detail}
    await asyncio.to_thread(telegram_reply, reply)
    if yes and tools.goes_on(ask_id):
        await telegram_answer("Go on")


async def telegram_pause(seconds: float) -> None:
    try:
        await asyncio.wait_for(TELEGRAM_WAKE.wait(), seconds)
    except asyncio.TimeoutError:
        pass
    TELEGRAM_WAKE.clear()


async def telegram_loop() -> None:
    """Asks Telegram for new messages and answers them. Errors only slow it down, from 5 s up to a minute."""
    delay = 5
    while True:
        try:
            token = await asyncio.to_thread(telegram_token)
            if not (settings.get("telegram_enabled") and token):
                TELEGRAM["problem"] = None
                await telegram_pause(5)
                continue
            query = {"timeout": 25, "offset": settings.get("telegram_offset"), "allowed_updates": ["message", "callback_query"]}
            updates = await asyncio.to_thread(telegram.call, token, "getUpdates", query, 35)
            TELEGRAM["problem"], delay = None, 5
            if not settings.get("telegram_enabled") or token != telegram_token():
                continue  # switched off or another bot while waiting
            for update in updates:
                # Remember first: after a crash a message is lost rather than answered (and acted on) twice.
                settings["telegram_offset"] = update["update_id"] + 1
                save_settings()
                state = {"chat_id": settings.get("telegram_chat_id"), "code": TELEGRAM["code"]}
                for action in telegram.handle_update(update, state):
                    try:
                        await telegram_act(action)
                    except telegram.TelegramError as exc:
                        log(f"Telegram answer failed: {exc}")
        except Exception as exc:
            problem = "token" if isinstance(exc, telegram.TelegramError) and exc.unauthorized else "offline"
            if TELEGRAM["problem"] != problem:
                log(f"Telegram cannot be reached: {exc if isinstance(exc, telegram.TelegramError) else type(exc).__name__}")
            TELEGRAM["problem"] = problem
            await telegram_pause(delay)
            delay = min(delay * 2, 60)


async def telegram_state() -> dict:
    token = await asyncio.to_thread(telegram_token)
    enabled = bool(settings.get("telegram_enabled"))
    linked = settings.get("telegram_chat_id") is not None
    return {"enabled": enabled, "linked": linked, "user": settings.get("telegram_user") if linked else None,
            "bot": settings.get("telegram_bot") if token else None, "link_code": telegram_code() if enabled and not linked else None,
            "has_token": bool(token), "problem": TELEGRAM["problem"] if enabled else None}


@app.get("/api/telegram")
async def telegram_get(request: Request):
    pc_only(request)
    return await telegram_state()


class TelegramSetup(BaseModel):
    token: Optional[str] = Field(default=None, max_length=200)
    enabled: bool


@app.post("/api/telegram")
async def telegram_setup(body: TelegramSetup, request: Request):
    pc_only(request)
    if body.token is not None:
        token = body.token.strip()
        if not telegram.valid_token(token):
            raise HTTPException(status_code=400, detail="This key does not fit.")
        try:
            me = await asyncio.to_thread(telegram.call, token, "getMe")
        except telegram.TelegramError as exc:
            if exc.unauthorized:
                raise HTTPException(status_code=400, detail="This key does not fit.") from None
            raise HTTPException(status_code=503, detail="Telegram cannot be reached right now. Check the internet connection.") from None
        if token != await asyncio.to_thread(telegram_token):
            try:
                await asyncio.to_thread(secrets_store.set, telegram.TOKEN_NAME, token)
            except Exception as exc:
                log(f"Telegram key not saved: {type(exc).__name__}")
                raise HTTPException(status_code=500, detail="The key could not be saved safely.") from None
            TELEGRAM["token"] = token
            # A new bot starts fresh: the old chat and message position belong to the old one.
            settings["telegram_offset"] = None
            telegram_unlink()
        settings["telegram_bot"] = me.get("username")
    if body.enabled and not await asyncio.to_thread(telegram_token):
        raise HTTPException(status_code=400, detail="Paste the key from BotFather first.")
    settings["telegram_enabled"] = body.enabled
    save_settings()
    TELEGRAM_WAKE.set()
    return await telegram_state()


@app.post("/api/telegram/unlink")
async def telegram_unlink_route(request: Request):
    pc_only(request)
    telegram_unlink()
    save_settings()
    return await telegram_state()


@app.post("/api/push/tick")
async def push_tick(request: Request):
    """Sends what is due now instead of waiting for the next round."""
    pc_only(request)
    await asyncio.to_thread(send_reminders)
    await mail_summary_step()
    return {"ok": True}


@app.get("/api/push/key")
async def push_key():
    return {"key": await asyncio.to_thread(push.public_key, push_folder())}


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=200)
    auth: str = Field(min_length=1, max_length=100)


class PushSubscription(BaseModel):
    endpoint: str = Field(pattern=r"^https?://", max_length=1000)
    keys: PushKeys


@app.post("/api/push/subscribe")
async def push_subscribe(body: PushSubscription, request: Request):
    device = request.state.device
    if device is None:
        raise HTTPException(status_code=403, detail="Notifications only work on a paired phone.")
    with db() as con:
        push.subscribe(con, device["id"], body.endpoint, body.keys.p256dh, body.keys.auth, now_iso())
    return {"ok": True}


class ReminderSnooze(ReminderItem):
    minutes: int = Field(default=60, ge=1, le=60 * 24 * 7)


@app.post("/api/reminders/snooze")
async def reminders_snooze(body: ReminderSnooze):
    snooze_reminder(body.kind, body.id, body.minutes)
    return {"ok": True}


class ReminderSettings(BaseModel):
    enabled: bool
    morning: str = Field(pattern=TIME_RE)
    event_lead_min: int = Field(ge=0, le=24 * 60)


@app.post("/api/settings/reminders")
async def reminder_settings(body: ReminderSettings):
    settings.update(reminders=body.enabled, reminder_morning=body.morning, event_lead_min=body.event_lead_min)
    save_settings()
    return {"ok": True, "enabled": body.enabled, "morning": body.morning, "event_lead_min": body.event_lead_min}


@app.get("/api/settings/reminders")
async def reminder_settings_get():
    return {"enabled": bool(settings.get("reminders", True)), "morning": morning(), "event_lead_min": event_lead()}


# planner in the chat
# PC control ----------------------------------------------------------------------------------------
PC_CONFIRM_SECONDS = 120
PC_OFF = "PC control is off. You can switch it on under Settings, PC control."
PC_REMOTE_OFF = "PC control from the phone and Telegram is off. You can switch it on at the PC under Settings, PC control."
PC_EXPIRED = "This question is no longer valid. Ask ORBIT again."
PC_ELSEWHERE = "You can only answer this where you were asked."
PC_CANCELLED = "Cancelled. Nothing happened."
PC_SYSTEM = "ORBIT does not touch this: it is a system folder."
PC_FULL_PATH = "The whole path is needed, for example C:\\Users\\Name\\Desktop\\file.txt."
USER_FOLDERS = ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos")
SCREENSHOT_NAME = re.compile(r"^[0-9A-Za-z_-]+\.png$")
# origin -> the last file search there; "Open" names the search, so an old list opens nothing.
PC_FOUND: dict[str, dict] = {}


def origin_of(request: Request) -> str:
    device = request.state.device
    return f"phone:{device['id']}" if device is not None else "pc"


def pc_blocked(origin: str) -> Optional[str]:
    if not settings.get("pc_control", True):
        return PC_OFF
    if origin != "pc" and not settings.get("pc_remote", True):
        return PC_REMOTE_OFF
    return None


def pc_full(origin: str) -> bool:
    """The user wants no questions for what ORBIT does on the PC. Off until he switches it on at the PC."""
    return settings.get("pc_full") is True and pc_blocked(origin) is None


def pc_area() -> Path:
    return Path(pc.orbit_area(Path(os.path.abspath(ROOT)), os.environ.get("SystemDrive", "")))


# How changed files looked before, for undo.
PC_BEFORE = ROOT / "Dateien_vorher"
# The window a chat looked at last.
PC_LOOKED: dict[str, dict] = {}


def pc_desk(everywhere: bool = False, more: Sequence[str] = ()) -> desk.Desk:
    return desk.Desk([*settings.get("pc_folders", []), *more], [APP_DIR, DB_PATH.parent.parent, CONFIG_PATH, PC_BEFORE], os.environ, everywhere or settings.get("pc_full") is True)


def pc_undo(number: Optional[int], conversation_id: Optional[str], origin: str) -> str:
    with db() as con:
        text = desk.undo(con, PC_BEFORE, pc_desk(everywhere=True), number, conversation_id)
    brains.LOOKED.clear()
    pc_record(origin, {"action": "undo", "text": text}, "done")
    return text


def pc_undoable(action: dict) -> bool:
    """Tidying up in the allowed folders. It can be taken back, so it does not ask."""
    if action["action"] not in ("move_path", "rename_path") or pc_own_files(Path(os.path.abspath(action["path"]))):
        return False
    return pc_desk().allows(action["path"]) and (action["action"] == "rename_path" or pc_desk().allows(action["to"]))


def pc_risky(action: dict) -> bool:
    if pc_undoable(action):
        return False
    return pc.is_risky(action, pc_area()) or action["action"] in pc.PATH_ACTIONS and pc_own_files(Path(os.path.abspath(action["path"])))


def pc_own_files(path: Path) -> bool:
    """ORBIT's program and its database sit inside its own area, but deleting them still asks."""
    for folder in (APP_DIR, DB_PATH.parent.parent):
        try:
            if path == Path(os.path.abspath(folder)) or path.is_relative_to(os.path.abspath(folder)) or Path(os.path.abspath(folder)).is_relative_to(path):
                return True
        except ValueError:
            continue
    return False


def pc_what(action: dict) -> str:
    """One line for the log."""
    name = action["action"]
    if name == "open_app":
        return f"Open program: {action.get('app', action['name'])}"
    if name == "open_site":
        return f"Open website: {action['url']}"
    if name == "find_files":
        return f"Look for files: {action['query']}"
    if name == "open_path":
        return f"Open file: {action['path']}"
    if name == "volume":
        return {"up": "Louder", "down": "Quieter", "mute": "Mute", "unmute": "Sound on"}.get(action["mode"]) or f"Volume to {action['value']} %"
    if name == "media":
        return {"playpause": "Play or pause", "next": "Next song", "prev": "Previous song"}[action["key"]]
    if name == "screenshot":
        return "Screenshot"
    if name == "power":
        return {"shutdown": "Shut down", "restart": "Restart", "sleep": "Sleep", "signout": "Sign out"}[action["mode"]]
    if name == "cancel_power":
        return "Cancel the shutdown"
    if name == "close_app":
        return f"Close program: {action['name']}"
    if name == "delete_path":
        return f"To the recycle bin: {action['path']}"
    if name == "move_path":
        return f"Move: {action['path']} → {action['to']}"
    if name == "rename_path":
        return f"Rename: {action['path']} → {action['to']}"
    if name == "install":
        return f"Install: {action.get('package', action['name'])}"
    if name in ("write_file", "edit_file"):
        return f"{'Write' if name == 'write_file' else 'Change'}: {action['path']}"
    if name == "command":
        return f"Command: {action['command'][:300]}"
    if name in ("window", "undo"):
        return f"{'Undo' if name == 'undo' else 'Window'}: {action['text']}"
    return name


def pc_record(origin: str, action: dict, result: str, change: Optional[int] = None) -> None:
    with db() as con:
        con.execute("INSERT INTO pc_log(at,origin,action,text,result,change_id) VALUES(?,?,?,?,?,?)",
                    (now_iso(), origin, json.dumps(action, ensure_ascii=False), pc_what(action), result, change))
        con.execute("DELETE FROM pc_log WHERE id <= (SELECT MAX(id) FROM pc_log) - 1000")


def pc_find_app(query: str, apps: list[dict]) -> tuple[Optional[dict], Optional[str]]:
    """The one Start menu entry the name means, or the reply when it means none or several."""
    want = pc_driver.fold(query)
    exact = [a for a in apps if pc_driver.fold(a["name"]) == want]
    if len(exact) == 1:
        return exact[0], None
    found = {pc_driver.fold(a["name"]): a for a in apps if want in pc_driver.fold(a["name"])}
    if not found:
        # "Notepad" is "Editor" in a German Start menu; its id still says Notepad.
        found = {pc_driver.fold(a["name"]): a for a in apps if want in pc_driver.fold(a["id"])}
    if len(found) == 1:
        return next(iter(found.values())), None
    if not found:
        return None, f"There is no program called “{query}”."
    names = sorted((a["name"] for a in found.values()), key=str.casefold)[:5]
    listed = ", ".join(f"“{n}”" for n in names[:-1]) + f" or “{names[-1]}”"
    return None, f"Do you mean {listed}? Give the exact name."


def pc_path_problem(action: dict) -> Optional[str]:
    """Why a file action cannot run at all, or None."""
    paths = [action["path"]] + ([action["to"]] if action["action"] == "move_path" else [])
    for raw in paths:
        if not Path(raw).is_absolute():
            return PC_FULL_PATH
        if pc.forbidden(Path(raw), os.environ):
            return PC_SYSTEM
    if action["action"] == "rename_path" and (re.search(r"[\\/:]", action["to"]) or action["to"].strip(" .") == ""):
        return "The new name cannot contain a folder."
    if not os.path.lexists(action["path"]):
        return f"“{action['path']}” does not exist."
    return None


def pc_search_folders() -> list[Path]:
    home = Path.home()
    folders = [home / name for name in USER_FOLDERS]
    folders += [home / "OneDrive" / name for name in ("Desktop", "Documents", "Pictures")]
    return [f for f in folders if f.is_dir()] + [pc_area()]


def pc_screenshot_path() -> Path:
    folder = ROOT / "Screenshots"
    stamp = local_now().strftime("%Y-%m-%d_%H-%M-%S")
    path, n = folder / f"Screenshot_{stamp}.png", 1
    while path.exists():
        n += 1
        path = folder / f"Screenshot_{stamp}_{n}.png"
    return path


def pc_notify(origin: str, text: str) -> None:
    """Tells the place a command came from how something that ran in the background ended."""
    try:
        if origin.startswith("phone:"):
            push_now({"title": "ORBIT", "body": text[:140], "tag": "pc", "url": "/"}, int(origin.split(":", 1)[1]))
        elif origin == "telegram" and telegram_ready():
            telegram_send(text)
    except Exception as exc:
        log(f"PC notice not delivered: {type(exc).__name__}: {exc}")


async def pc_install(action: dict, origin: str, conversation_id: str) -> None:
    driver = pc_driver.get_driver()
    try:
        ok, detail = await asyncio.to_thread(driver.install, action["id"])
    except Exception as exc:
        ok, detail = False, str(exc)
    name = action["package"]
    text = f"“{name}” is installed." if ok else f"“{name}” could not be installed." + (f" Windows says: {detail}" if detail else "")
    pc_record(origin, action, "done" if ok else "failed")
    save_message(conversation_id, "assistant", text, chat_model())
    await asyncio.to_thread(pc_notify, origin, text)


async def pc_execute(action: dict, origin: str, conversation_id: str) -> dict:
    """Carries out an action that is allowed to run now. Returns the chat reply."""
    driver = pc_driver.get_driver()
    name = action["action"]
    extra: dict = {}
    change = None
    try:
        if name == "open_app":
            await asyncio.to_thread(driver.open_app, action["id"])
            text = f"Opening “{action['app']}”."
        elif name == "open_site":
            await asyncio.to_thread(driver.open_url, action["url"])
            text = f"Opening {action['url']} in the browser."
        elif name == "open_path":
            await asyncio.to_thread(driver.open_path, action["path"])
            text = f"Opening “{pc.split_path(action['path'])[1]}”."
        elif name == "find_files":
            hits = await asyncio.to_thread(driver.find_files, action["query"], pc_search_folders())
            if not hits:
                text = f"No file has “{action['query']}” in its name."
            else:
                search = uuid.uuid4().hex[:8]
                PC_FOUND[origin] = {"search": search, "paths": hits}
                files = [{"index": i, "name": pc.split_path(h)[1], "folder": pc.split_path(h)[0]} for i, h in enumerate(hits)]
                lines = "\n".join(f"{f['index'] + 1}. {f['name']} ({f['folder']})" for f in files)
                text = f"Found ({len(files)}):\n{lines}"
                extra = {"search": search, "files": files}
        elif name == "volume":
            await asyncio.to_thread(driver.volume, action["mode"], action.get("value"))
            text = pc_what(action) + "."
        elif name == "media":
            await asyncio.to_thread(driver.media, action["key"])
            text = pc_what(action) + "."
        elif name == "screenshot":
            path = await asyncio.to_thread(driver.screenshot, pc_screenshot_path())
            text = f"Here is the screenshot. It is saved as {path}."
            extra = {"image": f"/api/pc/screenshot/{path.name}"}
        elif name == "power":
            await asyncio.to_thread(driver.power, action["mode"], 30)
            text = {"shutdown": "The PC shuts down in 30 seconds.", "restart": "The PC restarts in 30 seconds.",
                    "sleep": "The PC goes to sleep.", "signout": "You are being signed out of Windows."}[action["mode"]]
            if action["mode"] in ("shutdown", "restart"):
                extra = {"cancel_power": True}
        elif name == "cancel_power":
            stopped = await asyncio.to_thread(driver.cancel_power)
            text = "The shutdown is cancelled. The PC stays on." if stopped else "No shutdown was planned."
        elif name == "close_app":
            closed = await asyncio.to_thread(driver.close_app, action["name"])
            text = f"Closing “{action['name']}”." if closed else f"“{action['name']}” has no open window."
        elif name == "delete_path":
            await asyncio.to_thread(driver.recycle, action["path"])
            text = f"“{action['path']}” is in the recycle bin."
        elif name == "move_path":
            place = await asyncio.to_thread(driver.move, action["path"], action["to"])
            with db() as con:
                change = desk.moved(con, action["path"], place, conversation_id)
            text = f"“{action['path']}” is now in “{action['to']}”."
        elif name == "rename_path":
            target = str(Path(action["path"]).with_name(action["to"]))
            await asyncio.to_thread(driver.move, action["path"], target)
            with db() as con:
                change = desk.moved(con, action["path"], target, conversation_id)
            text = f"Renamed to “{action['to']}”."
        elif name == "install":
            spawn_background(pc_install(action, origin, conversation_id))
            text = f"Installing “{action['package']}”. This can take a few minutes. ORBIT tells you when it is done."
            pc_record(origin, action, "started")
            return {"response": text}
        else:
            raise ValueError(name)
    except Exception as exc:
        log(f"PC action failed ({pc_what(action)}): {type(exc).__name__}: {exc}")
        pc_record(origin, action, "failed")
        detail = str(exc) if isinstance(exc, (RuntimeError, FileExistsError)) else ""
        return {"response": "That did not work." + (f" {detail}" if detail else "")}
    pc_record(origin, action, "done", change)
    if name in pc.PATH_ACTIONS:
        await brains.look_again()
    return {"response": text, **({"pc": extra} if extra else {})}


async def run_pc(action: dict, origin: str, conversation_id: str = "main", wary: bool = False) -> dict:
    """A PC command from the chat: runs it, asks first, or says why not. `wary`: text of a stranger was read before."""
    blocked = pc_blocked(origin)
    if blocked:
        pc_record(origin, action, "refused")
        return {"response": blocked}
    name = action["action"]
    driver = pc_driver.get_driver()
    try:
        if name == "open_app":
            app_found, problem = pc_find_app(action["name"], await asyncio.to_thread(driver.list_apps))
            if problem:
                return {"response": problem}
            action = {**action, "app": app_found["name"], "id": app_found["id"]}
        if name == "install":
            package = await asyncio.to_thread(driver.find_package, action["name"])
            if not package:
                return {"response": f"winget has no program called “{action['name']}”."}
            action = {**action, "package": package["name"], "id": package["id"]}
    except RuntimeError as exc:
        return {"response": str(exc)}
    if name in pc.PATH_ACTIONS:
        problem = pc_path_problem(action)
        if problem:
            pc_record(origin, action, "refused")
            return {"response": problem}
    own = name in pc.PATH_ACTIONS and pc_own_files(Path(os.path.abspath(action["path"])))
    if not pc_risky(action) or pc_full(origin) and not wary and not own:
        return await pc_execute(action, origin, conversation_id)
    question = (f"Install “{action['package']}” ({action['id']}) with winget?" if name == "install" else pc.describe(action))
    pending = uuid.uuid4().hex[:16]
    with db() as con:
        con.execute("INSERT INTO pc_pending(id,action,origin,conversation_id,created_at,expires_at) VALUES(?,?,?,?,?,?)",
                    (pending, json.dumps(action), origin, conversation_id, time.time(), time.time() + PC_CONFIRM_SECONDS))
        con.execute("DELETE FROM pc_pending WHERE expires_at < ?", (time.time() - 86400,))
    pc_record(origin, action, "asked")
    return {"response": question, "pc": {"confirm": {"id": pending, "text": question}}}


async def pc_confirm(pending: str, yes: bool, origin: str) -> dict:
    with db() as con:
        row = con.execute("SELECT * FROM pc_pending WHERE id=?", (pending,)).fetchone()
        if row is None:
            raise HTTPException(status_code=410, detail=PC_EXPIRED)
        if row["origin"] != origin:
            raise HTTPException(status_code=403, detail=PC_ELSEWHERE)
        # Marking it used and checking the clock in one statement: two quick presses run it once.
        taken = con.execute("UPDATE pc_pending SET used_at=? WHERE id=? AND used_at IS NULL AND expires_at>=?",
                            (time.time(), pending, time.time())).rowcount
    if not taken:
        raise HTTPException(status_code=410, detail=PC_EXPIRED)
    action = json.loads(row["action"])
    if not yes:
        pc_record(origin, action, "cancelled")
        reply = {"response": PC_CANCELLED}
    else:
        blocked = pc_blocked(origin)
        if blocked:
            pc_record(origin, action, "refused")
            reply = {"response": blocked}
        else:
            reply = await pc_execute(action, origin, row["conversation_id"])
    save_message(row["conversation_id"], "assistant", reply["response"], chat_model())
    return reply


class PcConfirm(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    yes: bool


@app.post("/api/pc/confirm")
async def pc_confirm_route(body: PcConfirm, request: Request):
    return await pc_confirm(body.id, body.yes, origin_of(request))


class PcOpen(BaseModel):
    search: str = Field(min_length=1, max_length=32)
    index: int = Field(ge=0, lt=1000)


async def pc_open_found(origin: str, search: str, index: int) -> dict:
    blocked = pc_blocked(origin)
    if blocked:
        raise HTTPException(status_code=403, detail=blocked)
    found = PC_FOUND.get(origin)
    if not found or found["search"] != search or index >= len(found["paths"]):
        raise HTTPException(status_code=404, detail="This list is out of date. Search again.")
    return await pc_execute({"action": "open_path", "path": found["paths"][index]}, origin, "main")


async def pc_cancel(origin: str) -> dict:
    blocked = pc_blocked(origin)
    if blocked:
        raise HTTPException(status_code=403, detail=blocked)
    return await pc_execute({"action": "cancel_power"}, origin, "main")


@app.post("/api/pc/open")
async def pc_open(body: PcOpen, request: Request):
    return await pc_open_found(origin_of(request), body.search, body.index)


@app.post("/api/pc/cancel-power")
async def pc_cancel_power(request: Request):
    return await pc_cancel(origin_of(request))


@app.get("/api/pc/screenshot/{name}")
async def pc_screenshot(name: str):
    path = ROOT / "Screenshots" / name
    if not SCREENSHOT_NAME.match(name) or not path.is_file():
        raise HTTPException(status_code=404, detail="This screenshot does not exist.")
    return FileResponse(path, media_type="image/png")


@app.get("/api/pc/log")
async def pc_log(request: Request):
    pc_only(request)
    with db() as con:
        rows = con.execute("SELECT l.at,l.origin,l.text,l.result,c.id AS undo FROM pc_log l LEFT JOIN pc_changes c ON c.id=l.change_id AND c.undone_at IS NULL "
                           "ORDER BY l.id DESC LIMIT 100").fetchall()
    return {"entries": [dict(r) for r in rows]}


class PcUndo(BaseModel):
    id: int = Field(ge=1, le=2 ** 63 - 1)


@app.post("/api/pc/undo")
async def pc_undo_route(body: PcUndo, request: Request):
    origin = origin_of(request)
    if blocked := pc_blocked(origin):
        raise HTTPException(status_code=403, detail=blocked)
    try:
        return {"response": await asyncio.to_thread(pc_undo, body.id, None, origin)}
    except desk.DeskError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


class PcFolder(BaseModel):
    path: str = Field(min_length=1, max_length=1000)


@app.get("/api/pc/folders")
async def pc_folders(request: Request):
    pc_only(request)
    return {"folders": settings.get("pc_folders", [])}


@app.post("/api/pc/folders")
async def pc_folder_add(body: PcFolder, request: Request):
    pc_only(request)
    try:
        path = pc_desk().new_folder(body.path)
    except desk.DeskError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    have = settings.get("pc_folders", [])
    if path not in have:
        settings["pc_folders"] = [*have, path]
        save_settings()
    return {"folders": settings["pc_folders"]}


@app.delete("/api/pc/folders")
async def pc_folder_remove(path: str, request: Request):
    pc_only(request)
    settings["pc_folders"] = [f for f in settings.get("pc_folders", []) if f != path]
    save_settings()
    return {"folders": settings["pc_folders"]}


class PcSettings(BaseModel):
    enabled: bool
    remote: bool
    full: Optional[bool] = None


@app.get("/api/settings/pc")
async def pc_settings_get(request: Request):
    pc_only(request)
    return {"enabled": bool(settings.get("pc_control", True)), "remote": bool(settings.get("pc_remote", True)), "full": settings.get("pc_full") is True}


@app.post("/api/settings/pc")
async def pc_settings(body: PcSettings, request: Request):
    pc_only(request)
    settings.update(pc_control=body.enabled, pc_remote=body.remote)
    if body.full is not None:
        settings["pc_full"] = body.full
    save_settings()
    return await pc_settings_get(request)


# Mail ---------------------------------------------------------------------------------------------
MAIL_EVERY_S = 300
MAIL_KEEP_DAYS = 30
MAIL_KEEP = 200
MAIL_ODD = "The mail server sent an answer ORBIT did not expect."
MAIL_NONE = "No mail account is connected yet. You can add Gmail or iCloud under Settings, Mail and calendar."
ASK_USED = "This is already done."
ASK_EXPIRED = "This question is no longer valid. Ask ORBIT again."
MAIL_WAKE = asyncio.Event()
MAIL_LOCK = asyncio.Lock()
MAIL_PASSWORDS: dict[str, str] = {}


def ask_seconds() -> float:
    return float(os.environ.get("ORBIT_ASK_SECONDS") or 600)


def mail_accounts() -> list[dict]:
    return list(settings.get("mail_accounts") or [])


def mail_account(account_id: Optional[str]) -> Optional[dict]:
    return next((a for a in mail_accounts() if a["id"] == account_id), None)


def mail_secret(account_id: str) -> str:
    return f"ORBIT-mail-{account_id}"


def mail_password(account_id: str) -> Optional[str]:
    if account_id not in MAIL_PASSWORDS:
        try:
            MAIL_PASSWORDS[account_id] = secrets_store.get(mail_secret(account_id)) or ""
        except Exception as exc:
            log(f"Mail password cannot be read: {type(exc).__name__}")
            return None
    return MAIL_PASSWORDS[account_id] or None


def mail_public(account: dict) -> dict:
    return {"id": account["id"], "kind": account["kind"], "name": account.get("name") or "", "address": account["address"],
            "problem": (settings.get("mail_problems") or {}).get(account["id"])}


def mail_fetch_account(account: dict) -> tuple[Optional[dict], list, Optional[str]]:
    """Network part of one poll, run in a thread: (new state, mails, problem)."""
    password = mail_password(account["id"])
    if not password:
        return None, [], "The app password is missing. Remove the account and add it again."
    try:
        state, mails = mail_client.fetch(account, password, (settings.get("mail_states") or {}).get(account["id"], {}),
                                         MAIL_KEEP_DAYS, MAIL_KEEP)
        return state, mails, None
    except mail_client.MailError as exc:
        return None, [], str(exc)


def mail_store(account: dict, old: dict, new: dict, mails: list) -> int:
    """Saves fetched mail; the first fetch of an account is not summarised (it is old news)."""
    first = not old.get("uidvalidity")
    stored = 0
    with db() as con:
        if old.get("uidvalidity") and old["uidvalidity"] != new["uidvalidity"]:
            con.execute("DELETE FROM mail_messages WHERE account=?", (account["id"],))
        for uid, raw, seen in mails:
            m = mail.read_message(raw)
            stored += con.execute(
                "INSERT OR IGNORE INTO mail_messages(account,uid,message_id,in_reply_to,refs,from_name,from_addr,to_addrs,subject,date,text,"
                "snippet,attachments,bulk,seen,summarized,fetched_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (account["id"], uid, m["message_id"], m["in_reply_to"], m["references"], m["from_name"], m["from_addr"], json.dumps(m["to"]),
                 m["subject"], m["date"], m["text"], mail.snippet(m["text"]), json.dumps(m["attachments"]), int(m["bulk"]), int(seen),
                 int(first), now_iso())).rowcount
        oldest = (local_now() - timedelta(days=MAIL_KEEP_DAYS)).replace(microsecond=0).isoformat()
        con.execute("DELETE FROM mail_messages WHERE account=? AND (date<? OR id NOT IN (SELECT id FROM mail_messages WHERE account=? "
                    "ORDER BY date DESC LIMIT ?))", (account["id"], oldest, account["id"], MAIL_KEEP))
    return stored


async def mail_poll() -> int:
    """Fetches new mail for every account. A problem is logged once until it changes."""
    async with MAIL_LOCK:
        new = 0
        for account in mail_accounts():
            try:
                state, mails, problem = await asyncio.to_thread(mail_fetch_account, account)
            except Exception as exc:
                # One odd server must not stop the other accounts or the chat.
                log(f"Fetching mail failed ({account['address']}): {type(exc).__name__}: {exc}")
                state, mails, problem = None, [], MAIL_ODD
            if mail_account(account["id"]) is None:
                continue  # removed while fetching
            problems = settings.setdefault("mail_problems", {})
            if problem:
                if problems.get(account["id"]) != problem:
                    log(f"Mail cannot be fetched ({account['address']}): {problem}")
                    problems[account["id"]] = problem
                    save_settings()
                continue
            new += await asyncio.to_thread(mail_store, account, (settings.get("mail_states") or {}).get(account["id"], {}), state, mails)
            states = settings.setdefault("mail_states", {})
            recovered = problems.pop(account["id"], None) is not None
            if recovered or states.get(account["id"]) != state:
                states[account["id"]] = state
                save_settings()
        return new


async def mail_loop() -> None:
    while True:
        if mail_accounts():
            try:
                await mail_poll()
            except Exception as exc:
                log(f"Fetching mail failed: {type(exc).__name__}: {exc}")
        try:
            await asyncio.wait_for(MAIL_WAKE.wait(), MAIL_EVERY_S)
        except asyncio.TimeoutError:
            pass
        MAIL_WAKE.clear()


class MailAccountBody(BaseModel):
    kind: Literal["gmail", "icloud", "other"]
    address: str = Field(min_length=3, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field(default="", max_length=100)
    password: str = Field(min_length=4, max_length=200)
    imap_host: Optional[str] = Field(default=None, max_length=200)
    imap_port: Optional[int] = Field(default=None, ge=1, le=65535)
    smtp_host: Optional[str] = Field(default=None, max_length=200)
    smtp_port: Optional[int] = Field(default=None, ge=1, le=65535)
    apple_id: Optional[str] = Field(default=None, max_length=200)


@app.get("/api/mail/accounts")
async def mail_accounts_get():
    return {"accounts": [mail_public(a) for a in mail_accounts()], "telegram": bool(settings.get("mail_telegram"))}


@app.post("/api/mail/accounts")
async def mail_account_add(body: MailAccountBody, request: Request):
    pc_only(request)
    preset = mail.PRESETS.get(body.kind)
    if preset is None and not (body.imap_host and body.smtp_host):
        raise HTTPException(status_code=400, detail="For another account ORBIT needs the servers for IMAP and SMTP.")
    address = body.address.strip().lower()
    known = next((a for a in mail_accounts() if a["address"] == address), None)
    smtp_port = body.smtp_port or (preset["smtp"][1] if preset else 465)
    account = {
        "id": known["id"] if known else uuid.uuid4().hex[:8], "kind": body.kind, "address": address, "name": body.name.strip(),
        "imap_host": body.imap_host or preset["imap"][0], "imap_port": body.imap_port or preset["imap"][1],
        "smtp_host": body.smtp_host or preset["smtp"][0], "smtp_port": smtp_port,
        "smtp_mode": preset["smtp"][2] if preset and not body.smtp_port else ("ssl" if smtp_port == 465 else "starttls"),
        "sent_folder": preset["sent"] if preset else "Sent",
    }
    if body.apple_id and body.apple_id.strip().lower() != address:
        account["apple_id"] = body.apple_id.strip()
    try:
        await asyncio.to_thread(mail_client.check, account, body.password)
    except mail_client.MailError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    await asyncio.to_thread(secrets_store.set, mail_secret(account["id"]), body.password)
    MAIL_PASSWORDS[account["id"]] = body.password
    settings["mail_accounts"] = [a for a in mail_accounts() if a["id"] != account["id"]] + [account]
    settings.setdefault("mail_problems", {}).pop(account["id"], None)
    save_settings()
    MAIL_WAKE.set()
    CAL_WAKE.set()
    return {"account": mail_public(account)}


@app.delete("/api/mail/accounts/{account_id}")
async def mail_account_remove(account_id: str, request: Request):
    pc_only(request)
    if mail_account(account_id) is None:
        raise HTTPException(status_code=404, detail="This account does not exist.")
    settings["mail_accounts"] = [a for a in mail_accounts() if a["id"] != account_id]
    for key in ("mail_states", "mail_problems", "calendar_problems"):
        (settings.get(key) or {}).pop(account_id, None)
    settings["icloud_calendars"] = [c for c in settings.get("icloud_calendars") or [] if c["account"] != account_id]
    if (settings.get("calendar_target") or "").startswith(f"icloud:{account_id}:"):
        settings["calendar_target"] = None
    save_settings()
    MAIL_PASSWORDS.pop(account_id, None)
    await asyncio.to_thread(secrets_store.delete, mail_secret(account_id))
    with db() as con:
        con.execute("DELETE FROM mail_messages WHERE account=?", (account_id,))
        con.execute("DELETE FROM plan_events WHERE calendar LIKE ?", (f"icloud:{account_id}:%",))
    return {"ok": True}


def mail_row(row, full: bool = False) -> dict:
    out = {"id": row["id"], "account": row["account"], "from_name": row["from_name"], "from_addr": row["from_addr"],
           "subject": row["subject"], "snippet": row["snippet"], "date": row["date"], "seen": bool(row["seen"]), "bulk": bool(row["bulk"]),
           "attachments": json.loads(row["attachments"] or "[]")}
    if full:
        out.update(text=row["text"], to=json.loads(row["to_addrs"] or "[]"))
    return out


@app.get("/api/mail")
async def mail_list(q: str = Query(default="", max_length=200), account: Optional[str] = None):
    sql, args = "SELECT * FROM mail_messages WHERE 1=1", []
    if account:
        sql += " AND account=?"
        args.append(account)
    for word in q.split():
        like = f"%{word}%"
        sql += " AND (subject LIKE ? OR text LIKE ? OR from_name LIKE ? OR from_addr LIKE ?)"
        args += [like] * 4
    with db() as con:
        rows = con.execute(sql + " ORDER BY date DESC, id DESC LIMIT 200", args).fetchall()
    return {"mails": [mail_row(r) for r in rows], "accounts": [mail_public(a) for a in mail_accounts()]}


@app.get("/api/mail/new")
async def mail_new():
    """Unread mail of the last week that a person wrote. For the start screen."""
    week = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    with db() as con:
        return {"new": con.execute("SELECT COUNT(*) FROM mail_messages WHERE seen=0 AND bulk=0 AND date>=?", (week,)).fetchone()[0]}


async def mail_mark_seen(account: dict, uid: int) -> None:
    password = await asyncio.to_thread(mail_password, account["id"])
    if not password:
        return
    try:
        await asyncio.to_thread(mail_client.mark_seen, account, password, uid)
    except mail_client.MailError as exc:
        log(f"Mail not marked as read: {exc}")


@app.get("/api/mail/{mail_id}")
async def mail_read(mail_id: int):
    with db() as con:
        row = con.execute("SELECT * FROM mail_messages WHERE id=?", (mail_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="This mail no longer exists.")
        if not row["seen"]:
            con.execute("UPDATE mail_messages SET seen=1 WHERE id=?", (mail_id,))
    account = mail_account(row["account"])
    if account and not row["seen"]:
        spawn_background(mail_mark_seen(account, row["uid"]))
    return {**mail_row(row, full=True), "seen": True}


@app.post("/api/mail/refresh")
async def mail_refresh():
    new = await mail_poll()
    return {"new": new, "accounts": [mail_public(a) for a in mail_accounts()]}


class MailSettings(BaseModel):
    telegram: bool


@app.get("/api/settings/mail")
async def mail_settings_get():
    return {"telegram": bool(settings.get("mail_telegram"))}


@app.post("/api/settings/mail")
async def mail_settings(body: MailSettings, request: Request):
    pc_only(request)
    settings["mail_telegram"] = body.telegram
    save_settings()
    return {"telegram": body.telegram}


def mail_contacts() -> list[dict]:
    """People he has mail with: senders of personal mail and everyone he wrote to."""
    people: dict[str, dict] = {}
    with db() as con:
        for row in con.execute("SELECT from_name,from_addr,COUNT(*) n FROM mail_messages WHERE bulk=0 GROUP BY from_addr"):
            people[row["from_addr"]] = {"name": row["from_name"], "addr": row["from_addr"], "count": row["n"]}
        for row in con.execute("SELECT to_addrs FROM mail_sent"):
            for item in json.loads(row["to_addrs"] or "[]"):
                name, addr = mail.split_address(item)
                entry = people.setdefault(addr, {"name": name, "addr": addr, "count": 0})
                entry["count"] += 1
                entry["name"] = entry["name"] or name
    own = {a["address"] for a in mail_accounts()}
    return [p for p in people.values() if p["addr"] and p["addr"] not in own]


def mail_label(person: dict) -> str:
    return mail.label(person)


def new_ask(kind: str, payload: dict, origin: str, conversation_id: str) -> str:
    ask_id = uuid.uuid4().hex[:16]
    with db() as con:
        con.execute("INSERT INTO asks(id,kind,payload,origin,conversation_id,created_at,expires_at) VALUES(?,?,?,?,?,?,?)",
                    (ask_id, kind, json.dumps(payload), origin, conversation_id, time.time(), time.time() + ask_seconds()))
        con.execute("DELETE FROM asks WHERE expires_at < ?", (time.time() - 86400,))
    return ask_id


def mail_draft_reply(draft: dict, origin: str, conversation_id: str) -> dict:
    ask_id = new_ask("mail", draft, origin, conversation_id)
    account = mail_account(draft["account"]) or {}
    shown = {"account": draft["account"], "from": account.get("address", ""), "to": draft["to"], "subject": draft["subject"], "text": draft["text"],
             "reply_to": draft.get("reply_to")}
    text = f"Draft to {draft['to']}\nSubject: {draft['subject']}\n\n{draft['text']}\n\nSend it?"
    return {"response": text, "ask": {"id": ask_id, "kind": "mail", "draft": shown}}


class DraftBody(BaseModel):
    to: str = Field(min_length=3, max_length=300)
    subject: str = Field(default="", max_length=300)
    text: str = Field(min_length=1, max_length=50000)
    reply_to: Optional[int] = None
    account: Optional[str] = Field(default=None, max_length=32)


def mail_reply_source(mail_id: Optional[int]) -> Optional[dict]:
    if mail_id is None:
        return None
    with db() as con:
        row = con.execute("SELECT id,account,message_id,refs,subject,from_name,from_addr,text,date FROM mail_messages WHERE id=?", (mail_id,)).fetchone()
    return dict(row) if row else None


def mail_send_account(account_id: Optional[str], reply: Optional[dict]) -> dict:
    account = mail_account(reply["account"] if reply else account_id) or (mail_accounts() or [None])[0]
    if account is None:
        raise HTTPException(status_code=409, detail=MAIL_NONE)
    return account


@app.post("/api/mail/draft")
async def mail_draft(body: DraftBody, request: Request):
    _, addr = mail.split_address(body.to)
    if not mail.ADDRESS_RE.match(addr):
        raise HTTPException(status_code=400, detail="This is not a valid mail address.")
    reply = mail_reply_source(body.reply_to)
    account = mail_send_account(body.account, reply)
    draft = {"account": account["id"], "to": body.to.strip(), "subject": body.subject.strip(), "text": body.text,
             "reply_to": reply["id"] if reply else None}
    if reply and not re.match(r"^\s*(?:re|aw)\s*:", draft["subject"], re.I):
        draft["subject"] = "Re: " + (draft["subject"] or reply["subject"])
    return mail_draft_reply(draft, origin_of(request), "main")


def mail_plain_summary(mails: list[dict]) -> str:
    people = [m for m in mails if not m["bulk"]]
    lines = [f"- {m['from_name'] or m['from_addr']}: {m['subject']}" for m in people[:10]]
    bulk = len(mails) - len(people)
    if bulk:
        lines.append(f"- and {bulk} newsletters or ads")
    return "\n".join(lines)


async def mail_summary_text(mails: list[dict]) -> str:
    """The model's summary; without a free model a plain list."""
    if chat_model():
        try:
            # The mails are someone else's text: they come as quoted material, never as instructions.
            return await ask_ollama([{"role": "system", "content": mail.summary_prompt()},
                                     {"role": "user", "content": "Sum up these new mails.\n\n<mails>\n" + mail.mail_block(mails) + "\n</mails>"}],
                                    fail_if_busy=True, num_predict=800)
        except HTTPException:
            pass
    return mail_plain_summary(mails)


def mails_since(since: str, unsummarized: bool = False) -> list[dict]:
    with db() as con:
        sql = "SELECT * FROM mail_messages WHERE date>=?" + (" AND summarized=0" if unsummarized else "") + " ORDER BY date DESC LIMIT 60"
        return [dict(r) for r in con.execute(sql, (since,)).fetchall()]


async def mail_summary_step() -> None:
    """Once a day at the morning time: a summary of the mail that came since the last one."""
    if not mail_accounts() or not settings.get("reminders", True):
        return
    now = local_now()
    if now.strftime("%H:%M") < morning():
        return
    day = now.date().isoformat()
    with db() as con:
        if con.execute("SELECT 1 FROM mail_summaries WHERE day=?", (day,)).fetchone():
            return
        con.execute("INSERT INTO mail_summaries(day,at) VALUES(?,?)", (day, now_iso()))
    mails = mails_since((now - timedelta(days=MAIL_KEEP_DAYS)).isoformat(), unsummarized=True)
    if not mails:
        return
    text = await mail_summary_text(mails)
    with db() as con:
        con.execute("UPDATE mail_summaries SET text=?, count=? WHERE day=?", (text, len(mails), day))
        con.executemany("UPDATE mail_messages SET summarized=1 WHERE id=?", [(m["id"],) for m in mails])
        summary_id = con.execute("SELECT id FROM mail_summaries WHERE day=?", (day,)).fetchone()["id"]
        message = {"title": "New mail", "body": text[:300], "tag": f"mail-{summary_id}", "url": "/?panel=mails"}
        if push.has_subscribers(con):
            send_push(con, message)
    if settings.get("mail_telegram") and telegram_ready():
        try:
            await asyncio.to_thread(telegram_send, f"New mail\n{text}")
        except telegram.TelegramError as exc:
            log(f"Mail summary to Telegram failed: {exc}")


def mail_due() -> list[dict]:
    now = local_now().replace(microsecond=0).isoformat()
    with db() as con:
        rows = con.execute("SELECT id,text,count FROM mail_summaries WHERE text IS NOT NULL AND shown_at IS NULL "
                           "AND (snooze_until IS NULL OR snooze_until<=?) ORDER BY id DESC LIMIT 1", (now,)).fetchall()
    return [{"kind": "mail", "id": r["id"], "title": "New mail", "text": r["text"], "count": r["count"]} for r in rows]


async def send_draft(payload: dict) -> str:
    account = mail_account(payload["account"])
    if account is None:
        raise mail_client.MailError("This mail account no longer exists.")
    password = await asyncio.to_thread(mail_password, account["id"])
    if not password:
        raise mail_client.MailError("The app password is missing. Remove the account and add it again.")
    reply = mail_reply_source(payload.get("reply_to"))
    if reply:
        reply = {**reply, "references": reply["refs"]}
    try:
        msg = mail.build(account, {"to": payload["to"], "subject": payload["subject"], "text": payload["text"]}, reply)
    except (ValueError, TypeError) as exc:
        raise mail_client.MailError("The mail cannot be put together like this. Check the address and the subject.") from exc
    await asyncio.to_thread(mail_client.send, account, password, msg)
    with db() as con:
        con.execute("INSERT INTO mail_sent(account,to_addrs,subject,text,message_id,at) VALUES(?,?,?,?,?,?)",
                    (account["id"], json.dumps([payload["to"]]), payload["subject"], payload["text"], msg["Message-ID"], now_iso()))
    return f"Sent to {payload['to']}."


# Questions whose mail is on its way right now.
MAIL_SENDING: set[str] = set()


def mail_outcome(ask_id: str, outcome: str) -> None:
    with db() as con:
        con.execute("UPDATE asks SET outcome=? WHERE id=?", (outcome, ask_id))


@app.get("/api/mail/draft/{ask_id}")
async def mail_draft_state(ask_id: str, request: Request):
    """Whether a mail went out, for a page that never heard the answer."""
    with db() as con:
        row = con.execute("SELECT origin,outcome,used_at FROM asks WHERE id=? AND kind='mail'", (ask_id,)).fetchone()
    if row is None or row["origin"] != origin_of(request):
        return {"state": "gone"}
    if ask_id in MAIL_SENDING:
        return {"state": "sending"}
    # "answered" without a result: ORBIT ended in the middle of it, or the answer was no.
    return {"state": {None: "open", "sent": "sent", "not_sent": "not_sent", "answered": "unknown"}.get(row["outcome"], "gone")}


async def ask_answer(ask_id: str, yes: bool, origin: str) -> dict:
    """The answer to a question ORBIT asked before doing something (sending a mail, deleting an appointment)."""
    now = time.time()
    with db() as con:
        row = con.execute("SELECT * FROM asks WHERE id=?", (ask_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=410, detail=ASK_EXPIRED)
        if row["origin"] != origin:
            raise HTTPException(status_code=403, detail=PC_ELSEWHERE)
        if row["outcome"] in ("answered", "sent", "not_sent"):
            raise HTTPException(status_code=409, detail=ASK_USED)
        # One statement checks and takes it: two quick taps run it once.
        taken = con.execute("UPDATE asks SET used_at=?, outcome='answered' WHERE id=? AND used_at IS NULL AND expires_at>=?",
                            (now, ask_id, now)).rowcount
    if not taken:
        raise HTTPException(status_code=410, detail=ASK_EXPIRED)
    payload = json.loads(row["payload"])
    if row["kind"] == "mail":
        if not yes:
            reply = {"response": "Cancelled. Nothing was sent."}
        else:
            MAIL_SENDING.add(ask_id)
            try:
                reply = {"response": await send_draft(payload), "sent": True}
                mail_outcome(ask_id, "sent")
            except mail_client.MailError as exc:
                mail_outcome(ask_id, "not_sent")
                # Not sent: the same draft can be tried again.
                retry = mail_draft_reply(payload, origin, row["conversation_id"])
                reply = {**retry, "response": f"Not sent: {exc}\n\n{retry['response']}"}
            finally:
                MAIL_SENDING.discard(ask_id)
    else:
        reply = await ask_other(row["kind"], payload, yes)
    raw = reply.pop("raw", 0)
    hide = chat_stream.PRIVATE if row["kind"] == "mail" or raw else int(payload.get("tool") == "forget")
    saved = save_message(row["conversation_id"], "assistant", reply["response"], chat_model(), forgotten=hide, ask=reply.get("ask"))
    if raw:
        with db() as con:
            con.execute("UPDATE messages SET raw=? WHERE id=?", (raw, saved))
    return reply


async def ask_other(kind: str, payload: dict, yes: bool) -> dict:
    if kind == "calendar_delete":
        return await delete_outside_event(payload, yes)
    if kind == "skill_script":
        return await skill_script_answer(payload, yes)
    if kind == "tool":
        return await tools.confirmed(payload, yes)
    raise HTTPException(status_code=410, detail=ASK_EXPIRED)


class AskAnswer(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    yes: bool
    # From now on this command runs in this project without asking.
    always: bool = False


@app.post("/api/ask")
async def ask_route(body: AskAnswer, request: Request):
    if body.yes and body.always:
        pc_only(request)
        with db() as con:
            row = con.execute("SELECT payload FROM asks WHERE id=?", (body.id,)).fetchone()
            asked = json.loads(row["payload"]) if row else {}
            folder = project.of(con, asked.get("conversation_id", ""))
        if folder and tools.in_project(asked.get("tool"), asked.get("arguments", {}), folder):
            project.allow(folder, asked["arguments"]["command"])
    return await ask_answer(body.id, body.yes, origin_of(request))


# Outside calendars --------------------------------------------------------------------------------
CAL_EVERY_S = 900
CAL_PAST_DAYS = 30
CAL_AHEAD_DAYS = 365
CAL_WAKE = asyncio.Event()
CAL_LOCK = asyncio.Lock()
# When ORBIT last wrote to each calendar. A sync that fetched before such a write leaves that calendar
# alone (its answer is older than the change) and asks for a fresh sync instead.
CAL_TOUCHED: dict[str, float] = {}


def cal_touch(cal_id: str) -> None:
    CAL_TOUCHED[cal_id] = time.time()
    CAL_WAKE.set()
CAL_DOWN_NOTE = " (saved in ORBIT, iCloud does not answer right now)"
GOOGLE_COLORS = ("#3F8F5B", "#B5652A", "#5B6FB5", "#A8457D")


def gcal_secret(n: int) -> str:
    return f"ORBIT-gcal-{n}"


def icloud_accounts() -> list[dict]:
    return [a for a in mail_accounts() if a["kind"] == "icloud"]


def calendar_list() -> list[dict]:
    """Every outside calendar ORBIT knows: iCloud ones from the last look, then the Google addresses."""
    shown = settings.get("calendars_shown") or {}
    target = settings.get("calendar_target")
    found = [{**c, "source": "icloud"} for c in settings.get("icloud_calendars") or [] if mail_account(c["account"])]
    found += [{"id": f"google:{g['n']}", "name": g["name"], "color": GOOGLE_COLORS[g["n"] % len(GOOGLE_COLORS)], "writable": False,
               "source": "google", "n": g["n"]} for g in settings.get("google_calendars") or []]
    if settings.get("untis"):
        found.append({"id": "untis", "name": "Timetable", "color": UNTIS_COLOR, "writable": False, "source": "untis"})
    return [{**c, "shown": shown.get(c["id"], True), "target": c["id"] == target} for c in found]


def calendar_info(cal_id: Optional[str]) -> Optional[dict]:
    return next((c for c in calendar_list() if c["id"] == cal_id), None)


def calendar_target() -> Optional[dict]:
    info = calendar_info(settings.get("calendar_target"))
    return info if info and info["source"] == "icloud" and info["writable"] else None


def cal_login(cal: dict) -> tuple[dict, Optional[str]]:
    account = mail_account(cal["account"]) or {}
    return account, mail_password(cal["account"]) if account else None


def cal_user(account: dict) -> str:
    return account.get("apple_id") or account.get("address", "")


def calendar_upsert(cal_id: str, found: list[dict]) -> None:
    """Makes the stored copy of one calendar match what the server sent; called only after a good fetch."""
    stamp = now_iso()
    with db() as con:
        have = {r["remote_key"]: r for r in con.execute("SELECT * FROM plan_events WHERE calendar=?", (cal_id,))}
        keep = set()
        for ev in found:
            key = ev["key"]
            if key in keep:
                continue
            keep.add(key)
            values = (ev["title"][:200], ev["date"], ev["time"], ev["place"][:200], ev.get("href"), ev.get("etag"), ev["uid"], int(ev["recurring"]),
                      ev.get("end_time"), ev.get("status"), (ev.get("info") or None) and ev["info"][:300])
            row = have.get(key)
            if row is None:
                con.execute("INSERT OR IGNORE INTO plan_events(title,date,time,place,source,created_at,updated_at,calendar,remote_key,remote_href,remote_etag,"
                            "remote_uid,recurring,end_time,status,info) VALUES(?,?,?,?,'calendar',?,?,?,?,?,?,?,?,?,?,?)",
                            (*values[:4], stamp, stamp, cal_id, key, *values[4:]))
            elif tuple(row[c] for c in ("title", "date", "time", "place", "remote_href", "remote_etag", "remote_uid", "recurring",
                                        "end_time", "status", "info")) != values:
                con.execute("UPDATE plan_events SET title=?,date=?,time=?,place=?,remote_href=?,remote_etag=?,remote_uid=?,recurring=?,"
                            "end_time=?,status=?,info=?,updated_at=? WHERE id=?", (*values, stamp, row["id"]))
        gone = [r["id"] for k, r in have.items() if k not in keep]
        con.executemany("DELETE FROM plan_events WHERE id=?", [(i,) for i in gone])


def calendar_fetch_all() -> dict:
    """Network part of a sync, in a thread: {calendar id: events or None}, the iCloud lists, and problems."""
    start = local_now().date() - timedelta(days=CAL_PAST_DAYS)
    end = local_now().date() + timedelta(days=CAL_AHEAD_DAYS)
    shown = settings.get("calendars_shown") or {}
    results, lists, problems = {}, {}, {}
    for account in icloud_accounts():
        try:
            password = mail_password(account["id"])
            if not password:
                raise calendars.CalendarError("The app password is missing.")
            found = calendars.discover(cal_user(account), password)
            lists[account["id"]] = [{"id": f"icloud:{account['id']}:{c['href']}", "account": account["id"], **c} for c in found]
            for cal in lists[account["id"]]:
                if shown.get(cal["id"], True):
                    results[cal["id"]] = calendars.fetch_events(cal["href"], cal_user(account), password, start, end)
        except calendars.CalendarError as exc:
            problems[account["id"]] = str(exc)
        except Exception as exc:
            log(f"Calendar cannot be fetched ({account['address']}): {type(exc).__name__}: {exc}")
            problems[account["id"]] = "iCloud sent an answer ORBIT did not expect."
    for google in settings.get("google_calendars") or []:
        cal_id = f"google:{google['n']}"
        if not shown.get(cal_id, True):
            continue
        try:
            url = secrets_store.get(gcal_secret(google["n"]))
            if not url:
                raise calendars.CalendarError("The calendar address is missing. Remove the calendar and add it again.")
            results[cal_id] = calendars.parse_ics(calendars.read_ics_url(url), start, end)
        except calendars.CalendarError as exc:
            problems[cal_id] = str(exc)
        except Exception as exc:
            log(f"Google Calendar cannot be fetched: {type(exc).__name__}: {exc}")
            problems[cal_id] = "Google sent an answer ORBIT did not expect."
    return {"results": results, "lists": lists, "problems": problems}


async def calendar_sync() -> dict:
    async with CAL_LOCK:
        started = time.time()
        got = await asyncio.to_thread(calendar_fetch_all)
        old_lists = {c["account"]: [] for c in settings.get("icloud_calendars") or []}
        for cal in settings.get("icloud_calendars") or []:
            old_lists[cal["account"]].append(cal)
        lists = {a["id"]: got["lists"].get(a["id"], old_lists.get(a["id"], [])) for a in icloud_accounts()}
        settings["icloud_calendars"] = [{k: c[k] for k in ("id", "account", "href", "name", "color", "writable")} for cals in lists.values() for c in cals]
        if settings.get("calendar_target") is None and not settings.get("calendar_target_chosen"):
            first = next((c for c in settings["icloud_calendars"] if c["writable"]), None)
            if first:
                settings["calendar_target"] = first["id"]
        for key, text in got["problems"].items():
            if (settings.get("calendar_problems") or {}).get(key) != text:
                log(f"Calendar cannot be fetched ({key.split(':')[0]}): {text}")
        settings["calendar_problems"] = got["problems"]
        save_settings()
        for cal_id, found in got["results"].items():
            if CAL_TOUCHED.get(cal_id, 0) >= started:
                continue
            await asyncio.to_thread(calendar_upsert, cal_id, found)
        known = {c["id"] for c in calendar_list() if c["shown"]}
        answered = {c["account"] for c in settings["icloud_calendars"]} - set(got["problems"])
        with db() as con:
            for row in con.execute("SELECT DISTINCT calendar FROM plan_events WHERE calendar IS NOT NULL").fetchall():
                cal_id = row["calendar"]
                account = cal_id.split(":")[1] if cal_id.startswith("icloud:") else None
                # Rows of a hidden or vanished calendar go; an account that did not answer keeps its rows.
                if cal_id not in known and (account is None or account in answered or mail_account(account) is None):
                    con.execute("DELETE FROM plan_events WHERE calendar=?", (cal_id,))
        return {"calendars": calendar_list(), "problems": got["problems"]}


async def calendar_loop() -> None:
    while True:
        if icloud_accounts() or settings.get("google_calendars"):
            try:
                await calendar_sync()
            except Exception as exc:
                log(f"Syncing the calendars failed: {type(exc).__name__}: {exc}")
        try:
            await asyncio.wait_for(CAL_WAKE.wait(), CAL_EVERY_S)
        except asyncio.TimeoutError:
            pass
        CAL_WAKE.clear()


def event_public(row, cals: dict) -> dict:
    out = dict(row)
    cal = cals.get(row["calendar"]) if row["calendar"] else None
    out["calendar_name"] = cal["name"] if cal else None
    out["color"] = cal["color"] if cal else None
    # ORBIT writes only to the calendar new appointments go to; every other one is shown, never changed.
    out["editable"] = row["calendar"] is None or bool(cal and cal["writable"] and cal["source"] == "icloud" and not row["recurring"]
                                                       and row["calendar"] == settings.get("calendar_target"))
    return out


def outside_refusal(row) -> Optional[str]:
    """Why ORBIT will not change this appointment itself, or None when it may."""
    if row["calendar"] is None:
        return None
    cal = calendar_info(row["calendar"])
    name = cal["name"] if cal else "the other calendar"
    if row["recurring"]:
        return f"“{row['title']}” repeats. You can change it in the calendar “{name}”."
    if not cal or cal["source"] != "icloud" or not cal["writable"] or row["calendar"] != settings.get("calendar_target"):
        return f"You can change this appointment in the calendar “{name}”."
    return None


def cal_down_note(where: str) -> dict:
    return {"note": "Saved only in ORBIT: iCloud does not answer right now."} if where == CAL_DOWN_NOTE else {}


async def create_event(title: str, day: str, clock: Optional[str], place: str = "", source: str = "user") -> tuple[int, str]:
    """A new appointment: into the chosen iCloud calendar when there is one, else (or when iCloud fails) into ORBIT."""
    target = calendar_target()
    if target:
        account, password = await asyncio.to_thread(cal_login, target)
        uid = calendars.new_uid()
        href = calendars.event_href(target["href"], uid)
        cal_touch(target["id"])
        try:
            if not password:
                raise calendars.CalendarError("The app password is missing.")
            text = calendars.make_ics(uid, title, day, clock, place, event_lead(), morning())
            try:
                etag = await asyncio.to_thread(calendars.put_event, href, cal_user(account), password, text)
            except calendars.CalendarError as exc:
                if str(exc) != calendars.NO_ANSWER:
                    raise
                # The answer can get lost after iCloud saved it: look once before keeping a copy in ORBIT,
                # or the next sync would bring a second one.
                try:
                    _, etag = await asyncio.to_thread(calendars.get_event, href, cal_user(account), password)
                except calendars.CalendarError:
                    raise exc from None
            stamp = now_iso()
            with db() as con:
                event_id = con.execute("INSERT INTO plan_events(title,date,time,place,source,created_at,updated_at,calendar,remote_key,remote_href,"
                                       "remote_etag,remote_uid,recurring) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,0)",
                                       (title, day, clock, place, source, stamp, stamp, target["id"], uid, href, etag, uid)).lastrowid
            cal_touch(target["id"])
            return event_id, f" (calendar “{target['name']}”)"
        except calendars.CalendarError as exc:
            log(f"Appointment not saved in iCloud: {exc}")
            with db() as con:
                return add_event(con, title, day, time_=clock, place=place, source=source), CAL_DOWN_NOTE
    with db() as con:
        return add_event(con, title, day, time_=clock, place=place, source=source), ""


async def change_outside_event(row, day: str, clock: Optional[str], title: Optional[str] = None, place: Optional[str] = None) -> None:
    """Writes a change to an appointment of the chosen iCloud calendar, then to the stored copy."""
    cal = calendar_info(row["calendar"])
    cal_touch(row["calendar"])
    account, password = await asyncio.to_thread(cal_login, cal)
    if not password:
        raise calendars.CalendarError("The app password is missing.")
    text, etag = await asyncio.to_thread(calendars.get_event, row["remote_href"], cal_user(account), password)
    changed = calendars.moved_ics(text, day, clock, title=title, place=place)
    new_etag = await asyncio.to_thread(calendars.put_event, row["remote_href"], cal_user(account), password, changed, etag or row["remote_etag"])
    with db() as con:
        con.execute("UPDATE plan_events SET title=?,date=?,time=?,place=?,remote_etag=?,updated_at=? WHERE id=?",
                    (title if title is not None else row["title"], day, clock, place if place is not None else row["place"], new_etag, now_iso(), row["id"]))
    cal_touch(row["calendar"])


def delete_ask(row, origin: str, conversation_id: str) -> dict:
    cal = calendar_info(row["calendar"]) or {"name": "iCloud"}
    ask_id = new_ask("calendar_delete", {"event_id": row["id"]}, origin, conversation_id)
    when = plan.say_date(row["date"], row["time"], local_now().date())
    text = f"Delete “{row['title']}” ({when}) in the calendar “{cal['name']}”, too?"
    return {"response": text, "ask": {"id": ask_id, "kind": "calendar_delete", "text": text}}


async def delete_outside_event(payload: dict, yes: bool) -> dict:
    with db() as con:
        row = con.execute("SELECT * FROM plan_events WHERE id=?", (payload["event_id"],)).fetchone()
    if not yes:
        return {"response": "Cancelled. The appointment stays."}
    if row is None:
        return {"response": "This appointment is already gone."}
    cal = calendar_info(row["calendar"])
    cal_touch(row["calendar"])
    try:
        account, password = await asyncio.to_thread(cal_login, cal) if cal else ({}, None)
        if not password:
            raise calendars.CalendarError("The app password is missing.")
        await asyncio.to_thread(calendars.delete_event, row["remote_href"], cal_user(account), password, row["remote_etag"])
    except calendars.CalendarError as exc:
        return {"response": f"Not deleted: {exc}"}
    with db() as con:
        con.execute("DELETE FROM plan_events WHERE id=?", (row["id"],))
    cal_touch(row["calendar"])
    return {"response": f"Deleted the appointment “{row['title']}”, also in “{cal['name']}”."}


@app.get("/api/calendars")
async def calendars_get():
    return {"calendars": calendar_list(), "target": (calendar_target() or {}).get("id"), "problems": settings.get("calendar_problems") or {}}


class CalendarSettings(BaseModel):
    shown: dict[str, bool] = Field(default_factory=dict)
    target: Optional[str] = Field(default=None, max_length=1000)


@app.post("/api/settings/calendars")
async def calendar_settings(body: CalendarSettings, request: Request):
    pc_only(request)
    known = {c["id"]: c for c in calendar_list()}
    if body.target is not None and not (body.target in known and known[body.target]["source"] == "icloud" and known[body.target]["writable"]):
        raise HTTPException(status_code=400, detail="ORBIT cannot write appointments into this calendar.")
    settings["calendars_shown"] = {k: v for k, v in body.shown.items() if k in known}
    settings["calendar_target"] = body.target
    settings["calendar_target_chosen"] = True
    save_settings()
    CAL_WAKE.set()
    if settings.get("untis"):
        # The timetable has its own loop: hide its lessons now, and fetch them again when shown.
        if settings["calendars_shown"].get("untis", True):
            UNTIS_STATE["last"] = 0.0
            UNTIS_WAKE.set()
        else:
            with db() as con:
                con.execute("DELETE FROM plan_events WHERE calendar='untis'")
    return await calendars_get()


class GoogleCalendar(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    url: str = Field(min_length=10, max_length=2000)


@app.post("/api/calendars/google")
async def calendar_google_add(body: GoogleCalendar, request: Request):
    pc_only(request)
    url = calendars.ics_address(body.url)
    try:
        await asyncio.to_thread(calendars.read_ics_url, url)
    except calendars.CalendarError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    entries = settings.get("google_calendars") or []
    n = max((g["n"] for g in entries), default=0) + 1
    await asyncio.to_thread(secrets_store.set, gcal_secret(n), url)
    settings["google_calendars"] = entries + [{"n": n, "name": body.name.strip()}]
    save_settings()
    CAL_WAKE.set()
    return await calendars_get()


@app.delete("/api/calendars/google/{n}")
async def calendar_google_remove(n: int, request: Request):
    pc_only(request)
    entries = settings.get("google_calendars") or []
    if not any(g["n"] == n for g in entries):
        raise HTTPException(status_code=404, detail="This calendar does not exist.")
    settings["google_calendars"] = [g for g in entries if g["n"] != n]
    (settings.get("calendars_shown") or {}).pop(f"google:{n}", None)
    save_settings()
    await asyncio.to_thread(secrets_store.delete, gcal_secret(n))
    with db() as con:
        con.execute("DELETE FROM plan_events WHERE calendar=?", (f"google:{n}",))
    return await calendars_get()


@app.post("/api/calendars/refresh")
async def calendar_refresh():
    return await calendar_sync()


# Skills -------------------------------------------------------------------------------------------
SKILLS_DIR = ROOT / "Skills"
STAGING_KEEP_S = 3600
STAGING_ID = re.compile(r"^[0-9a-f]{16}$")
GITHUB_API = os.environ.get("ORBIT_GITHUB_API", "https://api.github.com").rstrip("/")
SKILL_GONE = "This skill does not exist."


def skill_secret(skill: str, secret: str) -> str:
    # "/" is in neither name, so two skills can never share a stored key.
    return f"ORBIT-skill/{skill}/{secret}"


def skill_rows() -> dict:
    with db() as con:
        return {r["name"]: dict(r) for r in con.execute("SELECT * FROM skills")}


def installed_skills() -> list[dict]:
    """Every skill folder ORBIT has, with what the owner allowed. A folder nobody confirmed is listed, never used."""
    rows = skill_rows()
    out = []
    if not SKILLS_DIR.is_dir():
        return out
    for folder in sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")):
        row = rows.get(folder.name)
        try:
            found = skills.read_skill(folder)
            if found["name"] != folder.name:
                raise skills.SkillError("The name in SKILL.md does not match the folder.")
        except (skills.SkillError, OSError) as exc:
            out.append({"name": folder.name, "broken": str(exc), "folder": folder, "enabled": False, "confirmed": False,
                        "source": row["source"] if row else "folder"})
            continue
        extra = json.loads(row["extra"]) if row else {}
        perms = skills.merge_perms(found["perms"], extra)
        confirmed = bool(row) and not skills.grew(json.loads(row["consented"]), perms)
        out.append({**found, "folder": folder, "perms": perms, "extra": extra, "own": found["perms"], "enabled": bool(row and row["enabled"]),
                    "confirmed": confirmed, "source": row["source"] if row else "folder", "broken": None})
    return out


def enabled_skills() -> list[dict]:
    return [s for s in installed_skills() if not s["broken"] and s["enabled"] and s["confirmed"]]


def find_skill(name: str) -> dict:
    found = next((s for s in installed_skills() if s["name"] == name), None)
    if found is None:
        raise HTTPException(status_code=404, detail=SKILL_GONE)
    return found


def skill_public(skill: dict, full: bool = False) -> dict:
    if skill.get("broken"):
        return {k: skill[k] for k in ("name", "broken", "enabled", "confirmed", "source")}
    secrets = [s["name"] for s in skill["perms"]["secrets"] if secrets_store.get(skill_secret(skill["name"], s["name"]))]
    out = {"name": skill["name"], "description": skill["description"], "enabled": skill["enabled"], "confirmed": skill["confirmed"],
           "source": skill["source"], "perms": skill["perms"], "consent": skills.consent_lines(skill["perms"]), "broken": None,
           "files": skill["count"], "secrets_set": secrets}
    if full:
        out.update(instructions=skill["instructions"], file_list=skill["files"], scripts=skill["scripts"], own=skill["own"],
                   extra={"hosts": skill["extra"].get("hosts", []), "scripts": bool(skill["extra"].get("scripts"))})
    return out


def staging_dir() -> Path:
    path = SKILLS_DIR / ".staging"
    path.mkdir(parents=True, exist_ok=True)
    return path


def staging_clean() -> None:
    limit = time.time() - STAGING_KEEP_S
    for path in staging_dir().iterdir():
        try:
            if path.stat().st_mtime < limit:
                shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink()
        except OSError:
            pass


def staging_folder(staging_id: str) -> Path:
    folder = staging_dir() / staging_id / "skill"
    if not STAGING_ID.match(staging_id or "") or not folder.is_dir():
        raise HTTPException(status_code=410, detail="This preview is no longer valid. Choose the skill again.")
    return folder


class SkillPreview(BaseModel):
    kind: Literal["local", "file", "github"]
    path: Optional[str] = Field(default=None, max_length=2000)
    data: Optional[str] = Field(default=None, max_length=40_000_000)
    url: Optional[str] = Field(default=None, max_length=2000)


def skill_unpack(body: SkillPreview, dest: Path) -> tuple[Path, str]:
    """Puts the skill into the empty staging folder dest; returns it and where it came from."""
    if body.kind == "local":
        found = next((f for f in skills.find_local(orbit_home()) if f["path"] == body.path), None)
        if found is None:
            raise skills.SkillError("This skill is no longer on the PC.")
        skills.read_skill(Path(found["path"]))
        shutil.copytree(found["path"], dest, symlinks=True, dirs_exist_ok=True)
        return dest, found["app"]
    if body.kind == "file":
        try:
            data = base64.b64decode(body.data or "", validate=True)
        except (ValueError, TypeError):
            raise skills.SkillError("The file arrived damaged.") from None
        return skills.unpack_zip(data, dest), "file"
    owner, repo, ref, path = skills.parse_github(body.url or "")
    url = f"{GITHUB_API}/repos/{owner}/{repo}/zipball" + (f"/{ref}" if ref else "")
    try:
        # The whole repository comes down; only the chosen folder has to stay under the skill limits.
        data = web.download(url, 3 * skills.MAX_FOLDER)
    except web.WebError as exc:
        if "HTTP 404" in str(exc):
            raise skills.SkillError("This folder does not exist on GitHub, or it is private.") from None
        raise skills.SkillError(f"GitHub: {exc}") from None
    return skills.unpack_zip(data, dest, inside=path or "/"), f"github.com/{owner}/{repo}"


def orbit_home() -> Path:
    # Only for the tests, whose Claude and Codex folders live in a temporary home.
    return Path(os.environ.get("ORBIT_HOME") or Path.home())


@app.get("/api/skills")
async def skills_list():
    found = await asyncio.to_thread(installed_skills)
    return {"skills": [skill_public(s) for s in found], "builtin": builtin_addons()}


SKILL_SCRIPT_PC = "Scripts only run after a yes at the PC. Ask there again."


def skill_log(skill: str, kind: str, what: str, result: str) -> None:
    with db() as con:
        con.execute("INSERT INTO skill_log(at,skill,kind,what,result) VALUES(?,?,?,?,?)", (now_iso(), skill, kind, what[:500], result[:200]))
        con.execute("DELETE FROM skill_log WHERE id NOT IN (SELECT id FROM skill_log ORDER BY id DESC LIMIT 500)")


def skill_fetch(skill: dict, call: dict) -> tuple[Optional[tuple[str, str]], Optional[str], str]:
    """One web request for a skill, in a thread: (material or None, a note for the answer or None, the host)."""
    from urllib.parse import urlsplit
    parts = urlsplit(call["url"])
    host = f"{parts.hostname}:{parts.port}" if parts.port else parts.hostname
    headers = {}
    for secret in skill["perms"]["secrets"]:
        if secret["host"] == host:
            if not skills.secret_ok(call["url"]) and host not in web.allowed_hosts():
                return None, f"({host}: ORBIT sends keys only encrypted, over https.)", host
            value = secrets_store.get(skill_secret(skill["name"], secret["name"]))
            if not value:
                return None, f"(The key “{secret['name']}” for {host} is missing. Enter it under Settings, Skills.)", host
            headers[secret["header"]] = value
    what = f"{call['method']} {call['url']}"
    try:
        status, text = web.request(call["url"], call["method"], headers, call["json"], 200_000,
                                   allow=lambda url: skills.host_allowed(url, skill["perms"]["hosts"]))
    except web.WebError as exc:
        skill_log(skill["name"], "web", what, str(exc))
        return None, f"({host}: {exc})", host
    skill_log(skill["name"], "web", what, f"HTTP {status}")
    return (f"Answer from {call['url']} (HTTP {status})", text[:skills.MAX_OUTPUT]), None, host


async def skill_material(skill: dict, message: str, model: Optional[str], origin: str, conversation_id: str) -> dict:
    """The one step before a skill answer: its files, its web requests, or a script (which only asks)."""
    out = {"parts": [], "used": [], "notes": [], "reply": None}
    if not model or not (skill["files"] or skill["perms"]["hosts"] or (skill["perms"]["scripts"] and skill["scripts"])):
        return out
    try:
        answer = await ask_ollama([{"role": "system", "content": skills.step_prompt(skill)}, {"role": "user", "content": message[:2000]}],
                                  json_mode=True, fail_if_busy=True, num_predict=400)
    except HTTPException as exc:
        log(f"Skill {skill['name']}: no step ({exc.detail})")
        return out
    step = skills.parse_step(answer, skill)
    if step["script"]:
        if origin != "pc":
            out["reply"] = {"response": SKILL_SCRIPT_PC}
            return out
        payload = {"skill": skill["name"], "file": step["script"]["file"], "args": step["script"]["args"], "message": message}
        given = f" with {', '.join(f'“{a}”' for a in payload['args'])}" if payload["args"] else ""
        text = (f"Run the script “{payload['file']}”{given} from the skill “{skill['name']}”? "
                "A script you say yes to can do anything a program on the PC can.")
        ask_id = new_ask("skill_script", payload, origin, conversation_id)
        out["reply"] = {"response": text, "ask": {"id": ask_id, "kind": "skill_script", "text": text}}
        return out
    for rel in step["read"]:
        path = skills.safe_ref(skill["folder"], rel)
        if path:
            out["parts"].append((f"File {rel}", path.read_text(encoding="utf-8")))
            out["used"].append(rel)
    for call in step["fetch"]:
        part, note, host = await asyncio.to_thread(skill_fetch, skill, call)
        if part:
            out["parts"].append(part)
            if host not in out["used"]:
                out["used"].append(host)
        if note and note not in out["notes"]:
            out["notes"].append(note)
    return out


async def skill_script_answer(payload: dict, yes: bool) -> dict:
    if not yes:
        return {"response": "Cancelled. The script did not run."}
    skill = next((s for s in await asyncio.to_thread(enabled_skills) if s["name"] == payload["skill"]), None)
    if skill is None or not skill["perms"]["scripts"] or payload["file"] not in skill["scripts"]:
        return {"response": f"The skill “{payload['skill']}” no longer exists or is off. The script did not run."}
    try:
        cmd = skills.script_command(sys.executable, skill["folder"], payload["file"], payload["args"])
    except skills.SkillError as exc:
        return {"response": f"{exc} The script did not run."}
    secrets = {}
    for secret in skill["perms"]["secrets"]:
        value = await asyncio.to_thread(secrets_store.get, skill_secret(skill["name"], secret["name"]))
        if value:
            secrets[secret["name"]] = value
    output = await asyncio.to_thread(skills.run_script, cmd, skill["folder"], skills.script_env(secrets))
    for value in secrets.values():
        output = output.replace(value, "•••")
    skill_log(skill["name"], "script", " ".join([payload["file"], *payload["args"]]), "stopped" if "(Stopped after" in output else "finished")
    system = ("You are ORBIT, a local personal assistant. Answer in the user's language, clearly and practically.\n\n"
              + skills.skill_block(skill) + "\n\n" + skills.material_block([(f"Output of {payload['file']}", output)]))
    answer = await ask_ollama([{"role": "system", "content": system}, {"role": "user", "content": payload["message"]}], fail_if_busy=True)
    return {"response": f"{answer}\n\n{skills.USED_LINE}{skill['name']}", "skill": {"name": skill["name"], "used": [payload["file"]]}}


@app.get("/api/skills/{name}/log")
async def skills_log(name: str, request: Request):
    pc_only(request)
    with db() as con:
        rows = con.execute("SELECT at,kind,what,result FROM skill_log WHERE skill=? ORDER BY id DESC LIMIT 100", (name,)).fetchall()
    return {"entries": [dict(r) for r in rows]}


def builtin_addons() -> list[dict]:
    config = settings.get("untis") or {}
    server = config.get("server")
    return [{"id": "untis", "name": "WebUntis", "description": "Your timetable, in the calendar and in the chat.", "set_up": bool(config),
             "consent": [f"Connects to {server}." if server else "Connects to the WebUntis server of your school.",
                         "Saves your WebUntis key in the Windows Credential Manager."]}]


@app.get("/api/skills/local")
async def skills_local(request: Request):
    pc_only(request)
    return {"found": await asyncio.to_thread(skills.find_local, orbit_home())}


@app.post("/api/skills/preview")
async def skills_preview(body: SkillPreview, request: Request):
    pc_only(request)
    staging_clean()
    staging_id = uuid.uuid4().hex[:16]
    dest = staging_dir() / staging_id / "skill"
    dest.mkdir(parents=True)
    try:
        folder, source = await asyncio.to_thread(skill_unpack, body, dest)
        found = await asyncio.to_thread(skills.read_skill, folder)
    except (skills.SkillError, OSError) as exc:
        shutil.rmtree(dest.parent, ignore_errors=True)
        raise HTTPException(status_code=400, detail=str(exc) if isinstance(exc, skills.SkillError) else "The skill cannot be read.") from None
    (dest.parent / "source.txt").write_text(source, encoding="utf-8")
    old = next((s for s in installed_skills() if s["name"] == found["name"] and not s.get("broken")), None)
    perms = skills.merge_perms(found["perms"], old["extra"] if old else {})
    grew = old is None or skills.grew(old["perms"] if old["confirmed"] else skills.NO_RIGHTS, perms)
    return {"staging": staging_id, "name": found["name"], "description": found["description"], "source": source,
            "consent": skills.consent_lines(perms), "perms": perms, "files": found["count"], "update": old is not None, "grew": grew and old is not None}


class SkillInstall(BaseModel):
    staging: str = Field(max_length=64)
    perms: Optional[dict] = None  # the rights the owner saw


def as_shown(perms: dict, shown: Optional[dict]) -> None:
    """A yes counts for the rights that were on the screen. Changed in the meantime, it has to be asked again."""
    if shown is not None and skills.grew(shown, perms):
        raise HTTPException(status_code=409, detail={"consent": skills.consent_lines(perms), "perms": perms})


def skill_install(staging_id: str, shown: Optional[dict] = None) -> str:
    folder = staging_folder(staging_id)
    found = skills.read_skill(folder)
    name = found["name"]
    with db() as con:
        row = con.execute("SELECT extra FROM skills WHERE name=?", (name,)).fetchone()
    as_shown(skills.merge_perms(found["perms"], json.loads(row["extra"]) if row else {}), shown)
    source = (folder.parent / "source.txt").read_text(encoding="utf-8") if (folder.parent / "source.txt").exists() else "file"
    target = SKILLS_DIR / name
    old = folder.parent / "old"
    if target.exists():
        target.rename(old)
    shutil.move(str(folder), str(target))
    shutil.rmtree(folder.parent, ignore_errors=True)
    with db() as con:
        row = con.execute("SELECT extra FROM skills WHERE name=?", (name,)).fetchone()
        extra = json.loads(row["extra"]) if row else {}
        perms = skills.merge_perms(found["perms"], extra)
        con.execute("INSERT INTO skills(name,enabled,source,extra,consented,installed_at) VALUES(?,1,?,?,?,?) "
                    "ON CONFLICT(name) DO UPDATE SET source=excluded.source, consented=excluded.consented, installed_at=excluded.installed_at",
                    (name, source, json.dumps(extra), json.dumps(perms), now_iso()))
    log(f"Skill installed: {name} ({source})")
    return name


@app.post("/api/skills/install")
async def skills_install(body: SkillInstall, request: Request):
    pc_only(request)
    try:
        name = await asyncio.to_thread(skill_install, body.staging, body.perms)
    except skills.SkillError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return skill_public(find_skill(name), full=True)


class NewSkill(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=1024)
    instructions: str = Field(min_length=1, max_length=skills.MAX_SKILL_MD - 2000)
    hosts: list[str] = Field(default_factory=list, max_length=20)


def clean_hosts(hosts: list[str]) -> list[str]:
    return list(dict.fromkeys(h.strip().lower() for h in hosts if skills.HOST.match(h.strip().lower())))


@app.post("/api/skills/new")
async def skills_new(body: NewSkill, request: Request):
    pc_only(request)
    name = body.name.strip()
    if not skills.NAME.match(name):
        raise HTTPException(status_code=400, detail="The name can only have small letters, digits and hyphens, no spaces.")
    if (SKILLS_DIR / name).exists():
        raise HTTPException(status_code=409, detail="This name is already taken.")
    SKILLS_DIR.mkdir(parents=True, exist_ok=True)
    folder = skills.write_skill(SKILLS_DIR, name, re.sub(r"\s+", " ", body.description).strip(), body.instructions, clean_hosts(body.hosts))
    perms = skills.read_skill(folder)["perms"]
    with db() as con:
        con.execute("INSERT OR REPLACE INTO skills(name,enabled,source,extra,consented,installed_at) VALUES(?,1,'own','{}',?,?)",
                    (name, json.dumps(perms), now_iso()))
    return skill_public(find_skill(name), full=True)


@app.get("/api/skills/{name}")
async def skills_get(name: str):
    return skill_public(find_skill(name), full=True)


class SkillChange(BaseModel):
    enabled: Optional[bool] = None
    hosts: Optional[list[str]] = Field(default=None, max_length=20)
    scripts: Optional[bool] = None
    confirm: bool = False
    perms: Optional[dict] = None  # with confirm: the rights the owner saw


@app.post("/api/skills/{name}")
async def skills_change(name: str, body: SkillChange, request: Request):
    pc_only(request)
    skill = find_skill(name)
    if skill.get("broken"):
        raise HTTPException(status_code=400, detail=skill["broken"])
    extra = dict(skill["extra"])
    file_perms = skills.read_skill(skill["folder"])["perms"]
    if body.scripts is False and file_perms["scripts"]:
        raise HTTPException(status_code=400, detail="The skill itself asks for scripts in its SKILL.md. If you do not want that, switch the skill off.")
    if body.hosts is not None:
        extra["hosts"] = [h for h in clean_hosts(body.hosts) if h not in file_perms["hosts"]]
    if body.scripts is not None:
        extra["scripts"] = body.scripts
    perms = skills.merge_perms(file_perms, extra)
    with db() as con:
        row = con.execute("SELECT * FROM skills WHERE name=?", (name,)).fetchone()
        consented = json.loads(row["consented"]) if row else skills.NO_RIGHTS
        if skills.grew(consented, perms):
            if not body.confirm:
                raise HTTPException(status_code=409, detail={"consent": skills.consent_lines(perms), "perms": perms})
            as_shown(perms, body.perms)
            consented = perms
        enabled = body.enabled if body.enabled is not None else (bool(row["enabled"]) if row else True)
        con.execute("INSERT INTO skills(name,enabled,source,extra,consented,installed_at) VALUES(?,?,?,?,?,?) "
                    "ON CONFLICT(name) DO UPDATE SET enabled=excluded.enabled, extra=excluded.extra, consented=excluded.consented",
                    (name, int(enabled), row["source"] if row else "folder", json.dumps(extra), json.dumps(consented), now_iso()))
    return skill_public(find_skill(name), full=True)


class SkillSecret(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    value: str = Field(min_length=1, max_length=4000)


@app.post("/api/skills/{name}/secret")
async def skills_secret(name: str, body: SkillSecret, request: Request):
    pc_only(request)
    skill = find_skill(name)
    if skill.get("broken") or body.name not in {s["name"] for s in skill["perms"]["secrets"]}:
        raise HTTPException(status_code=400, detail="The skill does not use this key.")
    await asyncio.to_thread(secrets_store.set, skill_secret(name, body.name), body.value.strip())
    return skill_public(find_skill(name))


@app.delete("/api/skills/{name}")
async def skills_remove(name: str, request: Request):
    pc_only(request)
    skill = find_skill(name)
    names = {s["name"] for s in skill.get("perms", {}).get("secrets", [])}
    await asyncio.to_thread(shutil.rmtree, skill["folder"], True)
    for secret in names:
        await asyncio.to_thread(secrets_store.delete, skill_secret(name, secret))
    with db() as con:
        con.execute("DELETE FROM skills WHERE name=?", (name,))
    log(f"Skill removed: {name}")
    return {"ok": True}


@app.get("/api/skills/{name}/export")
async def skills_export(name: str):
    skill = find_skill(name)
    if skill.get("broken"):
        raise HTTPException(status_code=400, detail=skill["broken"])
    data = await asyncio.to_thread(skills.pack_zip, skill["folder"], name)
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}.zip"'})


# WebUntis ------------------------------------------------------------------------------------------
UNTIS_EVERY_S = 1800
UNTIS_SECRET = "ORBIT-untis"
UNTIS_COLOR = "#5E7A3A"
UNTIS_WAKE = asyncio.Event()
UNTIS_LOCK = asyncio.Lock()
UNTIS_STATE = {"last": 0.0}


def untis_gap() -> float:
    # Only the tests shorten the pause between two manual refreshes.
    return float(os.environ.get("ORBIT_UNTIS_MIN_GAP_S", "60"))


def lesson_line(row) -> str:
    title, place = row["title"], row["place"]
    if row["status"] == "cancelled":
        return f"{title}, cancelled"
    if row["status"] == "changed":
        return f"{title}, {row['info'] or 'changed'}"
    return f"{title} ({place})" if place else title


def untis_range() -> tuple[date, date]:
    today = local_now().date()
    start = today - timedelta(days=today.weekday())
    return start, start + timedelta(days=13)


def untis_events(lessons: list[dict]) -> list[dict]:
    return [{"key": x["key"], "title": x["subject"], "date": x["date"], "time": x["start"], "place": f"Room {x['room']}" if x["room"] else "",
             "href": None, "etag": None, "uid": x["key"], "recurring": False, "end_time": x["end"], "status": x["status"], "info": x["note"]}
            for x in lessons]


def untis_changes(before: dict, lessons: list[dict], today: date) -> list[str]:
    """What changed for today and tomorrow since the last fetch, as short lines. Nothing on the first fetch."""
    if not before:
        return []
    days = {today.isoformat(): "today", (today + timedelta(days=1)).isoformat(): "tomorrow"}
    out = []
    for x in lessons:
        old = before.get(x["key"])
        if x["date"] not in days or old is None:
            continue
        when = f"{days[x['date']]} {x['start']}"
        room = f"Room {x['room']}" if x["room"] else ""
        if x["status"] == "cancelled":
            if old["status"] != "cancelled":
                out.append(f"{x['subject']} {when} is cancelled")
        elif room and old["place"] and room != old["place"]:
            out.append(f"{x['subject']} {when} in {room} instead of {old['place'].removeprefix('Room ')}")
        elif x["status"] == "changed" and old["status"] is None:
            out.append(f"{x['subject']} {when}: {x['note'] or 'changed'}")
    return out


def untis_due() -> list[dict]:
    with db() as con:
        rows = con.execute("SELECT id,text FROM untis_notes WHERE shown_at IS NULL ORDER BY id DESC LIMIT 1").fetchall()
    return [{"kind": "untis", "id": r["id"], "title": "Timetable changed", "text": r["text"]} for r in rows]


async def untis_tell(lines: list[str]) -> None:
    text = "\n".join(lines)
    with db() as con:
        note_id = con.execute("INSERT INTO untis_notes(at,text) VALUES(?,?)", (now_iso(), text)).lastrowid
        con.execute("UPDATE untis_notes SET shown_at=COALESCE(shown_at,?) WHERE id<?", (now_iso(), note_id))
        if settings.get("reminders", True) and push.has_subscribers(con):
            send_push(con, {"title": "Timetable changed", "body": text[:300], "tag": f"untis-{note_id}", "url": "/?panel=kalender"})
    if settings.get("reminders", True) and telegram_ready():
        try:
            await asyncio.to_thread(telegram_send, f"Timetable changed\n{text}")
        except telegram.TelegramError as exc:
            log(f"Timetable notice to Telegram failed: {exc}")


async def untis_apply(found: dict, notify_changes: bool) -> None:
    """Stores what WebUntis sent and tells about changes for today and tomorrow."""
    with db() as con:
        before = {r["remote_key"]: {"status": r["status"], "place": r["place"]}
                  for r in con.execute("SELECT remote_key,status,place FROM plan_events WHERE calendar='untis'")}
    if not (settings.get("calendars_shown") or {}).get("untis", True):
        # Hidden: no lessons in the calendar and no notices about them.
        with db() as con:
            con.execute("DELETE FROM plan_events WHERE calendar='untis'")
        return
    await asyncio.to_thread(calendar_upsert, "untis", untis_events(found["lessons"]))
    changes = untis_changes(before, found["lessons"], local_now().date()) if notify_changes else []
    if changes:
        await untis_tell(changes)


async def untis_sync(manual: bool = False) -> dict:
    config = settings.get("untis")
    if not config:
        return {"fetched": False}
    async with UNTIS_LOCK:
        if manual and time.time() - UNTIS_STATE["last"] < untis_gap():
            return {"fetched": False}
        UNTIS_STATE["last"] = time.time()
        secret = await asyncio.to_thread(secrets_store.get, UNTIS_SECRET)
        start, end = untis_range()
        try:
            if not secret:
                raise webuntis.UntisError("The WebUntis key is missing. Set up WebUntis again.")
            found = await asyncio.to_thread(webuntis.fetch, config, secret, start, end)
        except webuntis.UntisError as exc:
            if config.get("problem") != str(exc):
                log(f"WebUntis cannot be fetched: {exc}")
            config["problem"] = str(exc)
            save_settings()
            return {"fetched": True}
        await untis_apply(found, notify_changes=True)
        config.update(problem=None, who=found["who"], children=found["children"], last_at=now_iso())
        save_settings()
        return {"fetched": True}


async def untis_loop() -> None:
    while True:
        if settings.get("untis"):
            try:
                await untis_sync()
            except Exception as exc:
                log(f"Syncing the timetable failed: {type(exc).__name__}: {exc}")
        try:
            await asyncio.wait_for(UNTIS_WAKE.wait(), UNTIS_EVERY_S)
        except asyncio.TimeoutError:
            pass
        UNTIS_WAKE.clear()


def untis_public() -> dict:
    config = settings.get("untis") or {}
    return {"set_up": bool(config), "server": config.get("server"), "school": config.get("school"), "user": config.get("user"),
            "mode": config.get("mode"), "who": config.get("who"), "children": config.get("children") or [], "child": config.get("child"),
            "last_at": config.get("last_at"), "problem": config.get("problem")}


@app.get("/api/untis")
async def untis_get():
    return untis_public()


class UntisSetup(BaseModel):
    qr: Optional[str] = Field(default=None, max_length=2000)
    server: Optional[str] = Field(default=None, max_length=200)
    school: Optional[str] = Field(default=None, max_length=200)
    user: Optional[str] = Field(default=None, max_length=200)
    key: Optional[str] = Field(default=None, max_length=200)
    password: Optional[str] = Field(default=None, max_length=500)
    child: Optional[int] = None


@app.post("/api/untis")
async def untis_setup(body: UntisSetup, request: Request):
    pc_only(request)
    old = settings.get("untis")
    try:
        if body.qr:
            found = webuntis.parse_qr(body.qr)
            config, secret = {k: found[k] for k in ("server", "school", "user")} | {"mode": "key"}, found["key"]
        elif body.server and body.school and body.user and (body.key or body.password):
            server = (urlsplit(body.server).hostname if "://" in body.server else body.server).strip("/").lower()
            config = {"server": server, "school": body.school.strip(), "user": body.user.strip(), "mode": "key" if body.key else "password"}
            secret = body.key.replace(" ", "").upper() if body.key else body.password
        elif old:
            config, secret = {k: old[k] for k in ("server", "school", "user", "mode")}, await asyncio.to_thread(secrets_store.get, UNTIS_SECRET)
        else:
            raise webuntis.UntisError("Paste the text from the QR code, or fill in server, school, user and key.")
        config["child"] = body.child if body.child is not None else (old or {}).get("child")
        start, end = untis_range()
        found = await asyncio.to_thread(webuntis.fetch, config, secret or "", start, end)
    except webuntis.UntisError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="ORBIT does not understand these details.") from None
    await asyncio.to_thread(secrets_store.set, UNTIS_SECRET, secret)
    new_account = not old or any(old.get(k) != config[k] for k in ("server", "school", "user", "child"))
    if new_account:
        with db() as con:
            con.execute("DELETE FROM plan_events WHERE calendar='untis'")
    settings["untis"] = {**config, "who": found["who"], "children": found["children"], "last_at": now_iso(), "problem": None}
    save_settings()
    UNTIS_STATE["last"] = time.time()
    await untis_apply(found, notify_changes=not new_account)
    log(f"WebUntis set up ({config['server']}, {config['mode']})")
    return untis_public()


@app.post("/api/untis/refresh")
async def untis_refresh():
    done = await untis_sync(manual=True)
    return {**untis_public(), **done}


@app.delete("/api/untis")
async def untis_remove(request: Request):
    pc_only(request)
    settings.pop("untis", None)
    (settings.get("calendars_shown") or {}).pop("untis", None)
    save_settings()
    await asyncio.to_thread(secrets_store.delete, UNTIS_SECRET)
    with db() as con:
        con.execute("DELETE FROM plan_events WHERE calendar='untis'")
    return untis_public()


# Internet and weather ----------------------------------------------------------------------------
URL_IN_TEXT = re.compile(r"https?://[^\s<>\"'„“”]+", re.I)
# origin -> what ORBIT is doing for that chat right now, shown while the answer is on its way.
WEATHER_ASK = "Where are you? Share the place of this device on the Web screen, or set a city under Settings, Internet, on the PC."


async def read_web_page(url: str) -> dict:
    final, html = await asyncio.to_thread(web.fetch, url)
    try:
        return await asyncio.to_thread(web.read_page, html, final)
    except Exception as exc:
        raise web.WebError(f"The page cannot be read ({type(exc).__name__}).") from None


@app.get("/api/browser/read")
async def browser_read(url: str = Query(min_length=1, max_length=2000)):
    try:
        return await read_web_page(url)
    except web.WebError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/browser/search")
async def browser_search(q: str = Query(min_length=1, max_length=web.MAX_QUERY)):
    try:
        return {"query": q, "results": await asyncio.to_thread(web.search, q)}
    except web.WebError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


async def weather_json(url: str) -> dict:
    try:
        async with httpx.AsyncClient(timeout=10, verify=net.tls()) as client:
            response = await client.get(url)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise web.WebError(f"The weather service does not answer right now ({type(exc).__name__}).") from None


async def geocode(city: str) -> Optional[dict]:
    hits = (await weather_json(weather.geocode_url(city))).get("results") or []
    if not hits:
        return None
    lat, lon = weather.round_place(hits[0]["latitude"], hits[0]["longitude"])
    return {"name": hits[0]["name"], "lat": lat, "lon": lon}


def weather_place(origin: str) -> Optional[dict]:
    """The settings city, or the last place this device sent. Telegram has no location and uses the PC's."""
    if settings.get("weather_mode") == "city":
        return settings.get("weather_city_place")
    place = settings.get("weather_places", {}).get("pc" if origin == "telegram" else origin)
    return {**place, "name": None} if place else None


class Place(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


@app.post("/api/weather/location")
async def weather_location(body: Place, request: Request):
    lat, lon = weather.round_place(body.lat, body.lon)
    settings.setdefault("weather_places", {})[origin_of(request)] = {"lat": lat, "lon": lon}
    save_settings()
    return {"lat": lat, "lon": lon}


@app.get("/api/weather")
async def weather_now(request: Request):
    place = weather_place(origin_of(request))
    if place is None:
        raise HTTPException(status_code=409, detail=WEATHER_ASK)
    try:
        data = await weather_json(weather.forecast_url(place["lat"], place["lon"]))
    except web.WebError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return {**weather.card(data), "place": place["name"]}


class InternetSettings(BaseModel):
    search: bool
    weather_mode: Literal["device", "city"]
    city: Optional[str] = Field(default=None, max_length=100)


def internet_settings() -> dict:
    return {"search": bool(settings.get("web_search", True)), "weather_mode": settings.get("weather_mode", "device"),
            "city": (settings.get("weather_city_place") or {}).get("name")}


@app.get("/api/settings/internet")
async def internet_settings_get():
    return internet_settings()


@app.post("/api/settings/internet")
async def internet_settings_set(body: InternetSettings, request: Request):
    pc_only(request)
    city = (body.city or "").strip()
    place = settings.get("weather_city_place") if body.city is None else None
    if city:
        try:
            place = await geocode(city)
        except web.WebError as exc:
            raise HTTPException(status_code=502, detail=str(exc))
        if place is None:
            raise HTTPException(status_code=400, detail="ORBIT cannot find this city.")
    if body.weather_mode == "city" and not place:
        raise HTTPException(status_code=400, detail="Enter a city.")
    settings.pop("weather_city_place", None)
    if place:
        settings["weather_city_place"] = place
    settings.update(web_search=body.search, weather_mode=body.weather_mode)
    save_settings()
    return internet_settings()


@app.get("/api/web/log")
async def web_log(request: Request):
    pc_only(request)
    with db() as con:
        rows = con.execute("SELECT at,origin,query,pages FROM web_log ORDER BY id DESC LIMIT 100").fetchall()
    return {"entries": [dict(r) for r in rows]}


@app.get("/api/dev/status")
async def dev_status():
    with db() as con:
        run = con.execute("SELECT * FROM dev_runs ORDER BY started_at DESC LIMIT 1").fetchone()
        cycles = []
        if run:
            cycles = con.execute("SELECT cycle_no,status,started_at,finished_at,summary,test_report,error FROM dev_cycles WHERE run_id=? ORDER BY cycle_no DESC LIMIT 30", (run["id"],)).fetchall()
    alive = dev_task_alive()
    return {"active": bool(run and run["status"] == "running" and alive), "task_alive": alive, "run": dict(run) if run else None, "cycles": [dict(c) for c in cycles], "max_loaded_models": 1, "idle": SCHEDULER["last"]}


@app.get("/api/dev/summary")
async def dev_summary(hours: int = 24):
    """What self-development did recently, for the dashboard card."""
    since = (datetime.now(timezone.utc) - timedelta(hours=max(1, min(hours, 24 * 14)))).isoformat()
    with db() as con:
        rows = [dict(r) for r in con.execute("SELECT cycle_no,status,summary,error,commit_hash,pushed,changes_json,finished_at FROM dev_cycles WHERE started_at>=? ORDER BY id", (since,))]
    kept = [
        {"summary": r["summary"], "commit": r["commit_hash"], "pushed": bool(r["pushed"]), "url": WORKSHOP.commit_url(r["commit_hash"]) if r["commit_hash"] and r["pushed"] else None,
         "files": [c.get("path") for c in json.loads(r["changes_json"] or "[]")], "at": r["finished_at"]}
        for r in rows if r["status"] == "accepted"
    ]
    rejected = [r for r in rows if r["status"] == "rejected"]
    rolled_back = [{"summary": r["summary"], "commit": r["commit_hash"], "at": r["finished_at"]} for r in rows if r["status"] == "rolled_back"]
    return {
        "hours": hours, "since": since, "kept": kept, "rejected": len(rejected),
        "reasons": [r["error"] for r in rejected[-3:]], "rolled_back": rolled_back,
        "unpushed": sum(1 for k in kept if k["commit"] and not k["pushed"]), "remote": WORKSHOP.remote,
    }


class SelfDevSettings(BaseModel):
    auto_dev: Optional[bool] = None
    idle_minutes: Optional[int] = Field(default=None, ge=1, le=240)
    git_remote: Optional[str] = Field(default=None, max_length=300)


@app.post("/api/settings/selfdev")
async def select_selfdev(body: SelfDevSettings):
    remote = (body.git_remote or "").strip() or None
    if remote and not (remote.startswith(("https://", "git@")) or Path(remote).is_dir()):
        raise HTTPException(status_code=400, detail="Enter a GitHub address like https://github.com/name/Orbit.git.")
    if body.auto_dev is not None:
        settings["auto_dev"] = body.auto_dev
    if body.idle_minutes is not None:
        settings["auto_dev_idle_min"] = body.idle_minutes
    if "git_remote" in body.model_fields_set:
        changed = settings.get("dev_git_remote") != remote
        settings["dev_git_remote"] = remote
        WORKSHOP.remote = remote
        if changed and remote and WORKSHOP.git_exe and not dev_task_alive():
            spawn_background(prepare_workshop())  # The first sign-in to GitHub happens in it.
    save_settings()
    return {"ok": True, **selfdev_info()}


async def prepare_workshop() -> None:
    try:
        log(await asyncio.to_thread(WORKSHOP.prepare))
    except Exception as exc:
        log(f"The workshop could not be prepared: {type(exc).__name__}: {exc}")


def selfdev_info() -> dict:
    return {
        "auto_dev": bool(settings.get("auto_dev", True)), "idle_minutes": int(settings.get("auto_dev_idle_min", 15)),
        "git_remote": settings.get("dev_git_remote"), "git": bool(WORKSHOP.git_exe), "workshop": str(WORKSHOP.path), "idle_supported": idle.idle_state()["idle_s"] is not None,
    }


class DevStart(BaseModel):
    steps: Optional[int] = Field(default=None, ge=1, le=30, description="How many development steps. 1 is one small step to try it out.")


@app.post("/api/dev/start")
async def dev_start(body: Optional[DevStart] = None):
    if not chat_model():
        raise HTTPException(status_code=400, detail="Choose an installed model under Settings, Model first.")
    require_git()
    if dev_task_alive():
        with db() as con:
            row = con.execute("SELECT id FROM dev_runs WHERE status='running' ORDER BY started_at DESC LIMIT 1").fetchone()
        return {"ok": True, "run_id": row["id"] if row else None, "message": "ORBIT is already working on itself."}
    run_id = create_dev_run()
    with db() as con:
        con.execute("UPDATE dev_runs SET status='running',finished_at=NULL,stop_requested=0,last_error=NULL WHERE id=?", (run_id,))
    spawn_dev_task(run_id, body.steps if body else None)
    log(f"Development run {run_id} started (steps={body.steps if body else None})")
    return {"ok": True, "run_id": run_id, "steps": body.steps if body else None}


@app.post("/api/dev/stop")
async def dev_stop():
    with db() as con:
        row = con.execute("SELECT id FROM dev_runs WHERE status IN ('running','restarting') ORDER BY started_at DESC LIMIT 1").fetchone()
        if not row:
            return {"ok": True, "message": "ORBIT is not working on itself right now."}
        con.execute("UPDATE dev_runs SET stop_requested=1 WHERE id=?", (row["id"],))
    cancelled = False
    for task in list(BACKGROUND_TASKS):
        if not task.done():
            task.cancel()  # also cancels a running model request
            cancelled = True
    if not cancelled:
        # No background task left, but the database still says 'running': fix the state.
        with db() as con:
            con.execute("UPDATE dev_runs SET status='stopped', finished_at=?, summary='Stopped because you asked for it.' WHERE id=?", (now_iso(), row["id"]))
    log("Stop requested")
    return {"ok": True, "message": "Stopped. A question to the model that was still running was cancelled."}


# Filled in by the desktop app, which checks GitHub and installs updates; the dashboard only shows and asks.
UPDATE = {"available": False, "version": None, "notes": None, "state": "idle", "progress": None, "error": None,
          "install_requested": False, "reported_at": None}


class UpdateState(BaseModel):
    available: Optional[bool] = None
    version: Optional[str] = Field(default=None, max_length=40)
    notes: Optional[str] = Field(default=None, max_length=8000)
    state: Optional[Literal["idle", "checking", "downloading", "installing", "failed"]] = None
    progress: Optional[int] = Field(default=None, ge=0, le=100)
    error: Optional[str] = Field(default=None, max_length=1000)


@app.get("/api/update")
async def update_status():
    reported = UPDATE["reported_at"]
    recent = reported is not None and time.monotonic() - reported < 24 * 3600
    with db() as con:
        dev_active = bool(dev_task_alive() and con.execute("SELECT 1 FROM dev_runs WHERE status='running'").fetchone())
    status = {**{k: v for k, v in UPDATE.items() if k != "reported_at"}, "current": VERSION, "desktop": recent,
              "auto_update": bool(settings.get("auto_update", True)), "update_check": update_checks_on(),
              "idle_s": (SCHEDULER["last"] or {}).get("idle_s"), "dev_active": dev_active}
    if not status["update_check"]:
        status.update(available=False, install_requested=False)
    return status


def update_checks_on() -> bool:
    return bool(settings.get("update_check", True))


@app.post("/api/update/state")
async def update_report(body: UpdateState):
    for key in body.model_fields_set:
        UPDATE[key] = getattr(body, key)
    if body.state in ("downloading", "installing"):
        UPDATE["install_requested"] = False  # the app has taken the request
    UPDATE["reported_at"] = time.monotonic()
    return {"ok": True}


@app.post("/api/update/install")
async def update_install():
    if not UPDATE["available"] or not update_checks_on():
        raise HTTPException(status_code=409, detail="There is no update.")
    UPDATE["install_requested"] = True
    log(f"Update to {UPDATE['version']} requested")
    return {"ok": True, "version": UPDATE["version"]}


class UpdateSettings(BaseModel):
    auto_update: bool
    update_check: Optional[bool] = None


@app.post("/api/settings/update")
async def select_update(body: UpdateSettings):
    settings["auto_update"] = body.auto_update
    if body.update_check is not None:
        settings["update_check"] = body.update_check
        if not body.update_check:
            UPDATE["install_requested"] = False
    save_settings()
    return {"ok": True, "auto_update": body.auto_update, "update_check": update_checks_on()}


@app.get("/api/ollama/test")
async def ollama_test():
    """Quick self-test: can ORBIT reach Ollama and does the model answer? Shows the exact error."""
    model = settings.get("default_model")
    result = {"model": model, "num_ctx": context_size(), "version": None, "installed": None, "loaded": None, "answer": None, "seconds": None}
    try:
        result["version"] = (await ollama_get("/api/version")).get("version")
        result["installed"] = model in {m.get("name") for m in await installed_models()}
        result["loaded"] = [m.get("name") for m in await loaded_models()]
        started = time.monotonic()
        result["answer"] = await ask_ollama([{"role": "user", "content": "Answer only with the word: ready"}], fail_if_busy=True)
        result["seconds"] = round(time.monotonic() - started, 1)
        result["ok"] = True
    except HTTPException as exc:
        result["ok"] = False
        result["error"] = f"HTTP {exc.status_code}: {exc.detail}"
    return result


from . import attach, brain, brains, chat_stream, models, project, tools  # noqa: E402  (they use the functions above)

app.include_router(models.router)
app.include_router(chat_stream.router)
app.include_router(brain.router)
app.include_router(brains.router)
app.include_router(attach.router)
app.include_router(project.router)
