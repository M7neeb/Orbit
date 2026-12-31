"""Which program runs the model, getting it ready for a question, and the routes to choose and test it."""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import sqlite3
import time
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import AsyncIterator, Literal, Optional
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import engine, hardware, llama_server, main as orbit, net, pc_driver, secrets_store

router = APIRouter()
KEY_NAME = "ORBIT-model-key"
WINGET_ID = "ggml.llamacpp"  # the Vulkan build, which runs on AMD, NVIDIA and Intel cards
REST_AFTER_S = 30 * 60
# What the tools and a short chat need.
SMALLEST_OWN = 16384
# What a chat has chosen instead of the usual model. It holds for everything that is done for that chat.
CHOICE: ContextVar[Optional[dict]] = ContextVar("choice", default=None)
STATE: dict = {"ollama_limits": {}, "ollama_blind": set(), "server": None, "used": 0.0, "testing": False, "installing": False}


@dataclass(frozen=True)
class Target:
    connection: engine.Connection
    model: str
    context: int


def setting(name: str):
    choice = CHOICE.get()
    return choice[name] if choice and name in choice else orbit.settings.get(name)


@contextmanager
def using(choice: Optional[dict]):
    """`choice` as it stands with a chat, or None for the usual model."""
    token = CHOICE.set(as_settings(choice) if choice else None)
    try:
        yield
    finally:
        CHOICE.reset(token)


def as_settings(choice: dict) -> dict:
    if choice["connection"] == "llama":
        return {"connection": "llama", "llama_model": choice["model"], "llama_model_name": choice["name"]}
    return {"connection": choice["connection"], "openai_model" if choice["connection"] == "openai" else "default_model": choice["model"]}


def kind() -> str:
    value = setting("connection")
    return value if value in ("llama", "openai") else "ollama"


def name_of_choice() -> Optional[str]:
    if kind() == "llama":
        path = setting("llama_model")
        return setting("llama_model_name") or Path(path).stem if path else None
    return setting("openai_model" if kind() == "openai" else "default_model")


def context_limit() -> Optional[int]:
    """The most the chosen model can use, as far as ORBIT knows it."""
    if kind() == "llama":
        return llama_server.context_limit(setting("llama_model") or "")
    return STATE["ollama_limits"].get(setting("default_model")) if kind() == "ollama" else None


async def ask_ollama_limit() -> None:
    """How much an Ollama model can take, and whether it sees pictures."""
    model = setting("default_model")
    if kind() != "ollama" or not model or model in STATE["ollama_limits"]:
        return
    try:
        async with httpx.AsyncClient(timeout=10.0, trust_env=False, verify=net.tls()) as client:
            shown = (await client.post(orbit.OLLAMA_URL + "/api/show", json={"model": model})).json()
        info, can = shown.get("model_info") or {}, shown.get("capabilities")
        if can and "vision" not in can:
            STATE["ollama_blind"].add(model)
        STATE["ollama_limits"][model] = next((int(v) for k, v in info.items() if k.endswith(".context_length") and v), None)
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        pass  # Asked again next time.


def context_choices() -> list[int]:
    limit = context_limit()
    return [n for n in orbit.CONTEXT_CHOICES if not limit or n < limit] + ([limit] if limit else [])


def context_choice() -> int | Literal["auto"]:
    """What he chose. A size chosen for a bigger model counts as the most this one can use."""
    value, limit = orbit.settings.get("num_ctx", "auto"), context_limit()
    return min(value, limit) if limit and isinstance(value, int) else value


def sees_pictures() -> bool:
    """llama.cpp needs a second file for pictures, next to the model. The others say no when they are asked and cannot."""
    if kind() == "ollama":
        return setting("default_model") not in STATE["ollama_blind"]
    return kind() != "llama" or llama_server.eyes(setting("llama_model") or "") is not None


def context_size() -> int:
    size, limit = wanted_context(), context_limit()
    return min(size, limit) if limit else size


def wanted_context() -> int:
    # The size in the settings was chosen for the usual model. For another one it may be far too much.
    own = CHOICE.get() is not None and CHOICE.get() != {k: orbit.settings.get(k) for k in CHOICE.get()}
    value = "auto" if own else orbit.settings.get("num_ctx", "auto")
    if kind() == "llama" and value == "auto":
        # llama.cpp moves what does not fit into the PC's memory, so the graphics card is not the limit here.
        return 32768 if (orbit.HARDWARE.get("ram_gb") or 0) >= 24 else 16384
    return max(SMALLEST_OWN, hardware.recommended_context(orbit.HARDWARE)) if own else orbit.context_size()


def is_online(url: Optional[str]) -> bool:
    """True when questions would leave the house."""
    host = urlsplit(url or "").hostname or ""
    if host in ("", "localhost") or host.endswith(".local"):
        return False
    try:
        return not (ipaddress.ip_address(host).is_private or ipaddress.ip_address(host).is_loopback)
    except ValueError:
        return True


# getting ready ------------------------------------------------------------------------------------
def program() -> Optional[Path]:
    return llama_server.find_program(orbit.ROOT / "Programme" / "llama.cpp", orbit.settings.get("llama_program"))


def server() -> llama_server.Server:
    path = program()
    if path is None:
        raise engine.EngineError("llama.cpp is not installed yet. Install it under Settings, Model.", "refused")
    current: Optional[llama_server.Server] = STATE["server"]
    if current is None or current.program != path:
        if current is not None:
            current.stop_now()
        current = STATE["server"] = llama_server.Server(path, orbit.ROOT / "Protokolle" / "llama.log")
    current.context = context_size()
    return current


def chosen_setup(model: str) -> llama_server.Setup:
    known = llama_server.setups(orbit.HARDWARE.get("cpu_threads"))
    wanted = (orbit.settings.get("llama_setups") or {}).get(model, {}).get("setup")
    return next((s for s in known if s.id == wanted), known[0])


async def free_ollama() -> None:
    """The graphics card holds one model: ORBIT's own Ollama models make room for llama.cpp."""
    try:
        loaded = {str(m.get("name")) for m in await orbit.loaded_models() if m.get("name")}
    except HTTPException:
        return  # Ollama is not running
    for name in sorted(loaded & orbit.own_models()):
        await orbit.unload_model(name)


async def stop_server() -> None:
    if STATE["server"] is not None:
        await STATE["server"].stop()


@asynccontextmanager
async def ready(model: Optional[str] = None) -> AsyncIterator[Target]:
    """Loads what is needed and gives the address to ask. Only called while MODEL_LOCK is held."""
    choice = model or name_of_choice()
    if not choice:
        raise engine.EngineError("No model is chosen yet.", "refused")
    try:
        if kind() == "llama":
            running, path = server(), setting("llama_model")
            if not running.alive():
                await free_ollama()
            await running.start(path, chosen_setup(path))
            yield Target(running.connection(), "local", running.loaded_context)
        elif kind() == "openai":
            await stop_server()
            url = orbit.settings.get("openai_url") or ""
            key = await asyncio.to_thread(secrets_store.get, KEY_NAME) or ""
            yield Target(engine.Connection("openai", url, key, extras=False), choice, context_size())
        else:
            await stop_server()
            await orbit.ensure_model(choice)
            yield Target(engine.Connection("ollama", orbit.OLLAMA_URL), choice, context_size())
    finally:
        STATE["used"] = time.monotonic()


# the choice of a chat -----------------------------------------------------------------------------
def init(con: sqlite3.Connection) -> None:
    if "model" not in {row["name"] for row in con.execute("PRAGMA table_info(conversations)")}:
        con.execute("ALTER TABLE conversations ADD COLUMN model TEXT")


def of_chat(con: sqlite3.Connection, chat: str) -> Optional[dict]:
    """What was chosen in this chat: the program, the model for it and its name. None is the usual model."""
    row = con.execute("SELECT model FROM conversations WHERE id=?", (chat,)).fetchone()
    return json.loads(row["model"]) if row and row["model"] else None


def number(connection: str, model: str) -> str:
    """How the screens name a model. The place of a file on this PC is nothing a phone has to know."""
    return f"{connection}:{hashlib.sha256(model.encode()).hexdigest()[:16] if connection == 'llama' else model}"


def shown(choice: Optional[dict]) -> Optional[dict]:
    return {"id": number(choice["connection"], choice["model"]), "name": choice["name"], "online": choice["connection"] == "openai" and is_online(orbit.settings.get("openai_url"))} if choice else None


async def offers() -> list[dict]:
    """Every model a chat can talk to."""
    settings, out = orbit.settings, []

    async def of_ollama() -> Optional[list[dict]]:
        try:
            return [m for m in await orbit.installed_models() if m.get("name") and not orbit.is_embed_model(m["name"])]
        except HTTPException:
            return None
    # Looking through the drives and asking an Ollama that is not there both take a moment.
    ollama, runs, files = await asyncio.gather(of_ollama(), asyncio.to_thread(program), asyncio.to_thread(model_list))
    if runs:
        for m in files:
            # What Ollama holds is offered under the names it has there, as long as Ollama runs.
            if ollama is None or not m.name.endswith(" (Ollama)"):
                out.append({"connection": "llama", "model": m.path, "name": m.name, "size": m.size, "sees": llama_server.eyes(m.path) is not None, "online": False})
    for m in ollama or []:
        out.append({"connection": "ollama", "model": m["name"], "name": m["name"].removesuffix(":latest"), "size": m.get("size"), "sees": "vision" in (m.get("capabilities") or []), "online": False})
    if settings.get("openai_url") and settings.get("openai_model"):
        out.append({"connection": "openai", "model": settings["openai_model"], "name": settings["openai_model"], "size": None, "sees": True, "online": is_online(settings["openai_url"])})
    return out


async def find(wanted: str, origin: str) -> dict:
    found = next((m for m in await offers() if number(m["connection"], m["model"]) == wanted), None)
    if found is None:
        raise HTTPException(status_code=404, detail="ORBIT does not find this model any more.")
    if found["online"] and origin != "pc":
        raise HTTPException(status_code=403, detail="A model on the internet can only be chosen at the PC.")
    return {k: found[k] for k in ("connection", "model", "name")}


def keep(con: sqlite3.Connection, chat: str, choice: Optional[dict]) -> None:
    con.execute("UPDATE conversations SET model=? WHERE id=?", (json.dumps(choice) if choice else None, chat))


def claim(choice: Optional[dict]) -> None:
    """Ollama models that ORBIT loads itself are the only ones it may unload again."""
    if choice and choice["connection"] == "ollama" and (orbit.settings.get("former_models") or [None])[0] != choice["model"]:
        orbit.remember_former(choice["model"])
        orbit.save_settings()


def awake() -> bool:
    return STATE["server"] is not None and STATE["server"].alive()


def beginning(messages: list[dict], tools: Optional[list[dict]]) -> str:
    """What stands before every question of a chat: the instructions and the tools."""
    return json.dumps([messages[0]["content"] if messages and messages[0]["role"] == "system" else "", tools or []])


async def rest_when_unused() -> None:
    """Gives the graphics card and the memory back after half an hour without a question."""
    running = STATE["server"]
    if running is None or not running.alive() or orbit.MODEL_LOCK.locked() or time.monotonic() - STATE["used"] < REST_AFTER_S:
        return
    async with orbit.MODEL_LOCK:
        await running.stop()
    orbit.log("llama.cpp stopped after half an hour without a question")


def close() -> None:
    if STATE["server"] is not None:
        STATE["server"].stop_now()


async def problems() -> list[dict]:
    def problem(code: str, text: str, fix: str) -> list[dict]:
        return [{"code": code, "level": "error", "text": text, "fix": fix}]

    if kind() == "llama" and program() is None:
        return problem("llama_missing", "llama.cpp is not installed.", "Install it under Settings, Model.")
    if not name_of_choice():
        return problem("no_model", "No model is chosen yet.", "Choose one under Settings, Model.")
    if kind() == "llama" and not Path(orbit.settings["llama_model"]).is_file():
        return problem("model_missing", "The chosen model file is gone.", "Choose another one under Settings, Model.")
    return []


# routes -------------------------------------------------------------------------------------------
def model_list() -> list[llama_server.Model]:
    folders = [Path(f) for f in orbit.settings.get("model_folders") or []]
    return llama_server.find_models([orbit.ROOT / "Modelle", *folders, *llama_server.usual_folders(Path.home())], Path.home() / ".ollama" / "models")


async def overview() -> dict:
    settings, running = orbit.settings, STATE["server"]
    path, found = await asyncio.gather(asyncio.to_thread(program), asyncio.to_thread(model_list))
    try:
        ollama = {"online": True, "models": [{"name": m.get("name"), "size": m.get("size")} for m in await orbit.installed_models()]}
    except HTTPException:
        ollama = {"online": False, "models": []}
    if ollama["online"]:
        await ask_ollama_limit()
    return {
        "connection": kind(), "model": name_of_choice(), "think": bool(settings.get("think")), "context": context_size(),
        "context_choice": context_choice(), "context_choices": context_choices(), "context_limit": context_limit(),
        "context_loaded": running.loaded_context if running and running.alive() else None,
        "online": kind() == "openai" and is_online(settings.get("openai_url")), "testing": STATE["testing"], "installing": STATE["installing"],
        "problems": await problems() if kind() != "ollama" else [],
        "llama": {"program": str(path) if path else None, "model": settings.get("llama_model"), "running": bool(running and running.alive()),
                  "models": [asdict(m) for m in found], "folders": settings.get("model_folders") or [], "tests": settings.get("llama_setups") or {}},
        "ollama": {**ollama, "url": orbit.OLLAMA_URL, "model": settings.get("default_model")},
        "openai": {"url": settings.get("openai_url"), "model": settings.get("openai_model"),
                   "has_key": bool(await asyncio.to_thread(secrets_store.get, KEY_NAME))},
    }


class ChatModel(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=100)
    # None goes back to the usual model.
    model: Optional[str] = Field(default=None, max_length=1100)


@router.get("/api/chat/models")
async def chat_models():
    usual = {"connection": kind(), "model": orbit.settings.get({"llama": "llama_model", "openai": "openai_model"}.get(kind(), "default_model")), "name": name_of_choice()}
    return {"models": [{"id": number(m["connection"], m["model"]), **{k: m[k] for k in ("connection", "name", "size", "sees", "online")}} for m in await offers()],
            "usual": number(usual["connection"], usual["model"]) if usual["model"] else None}


@router.post("/api/chat/model")
async def chat_model_set(body: ChatModel, request: Request):
    choice = await find(body.model, orbit.origin_of(request)) if body.model else None
    with orbit.db() as con:
        if not con.execute("SELECT 1 FROM conversations WHERE id=?", (body.conversation_id,)).fetchone():
            raise HTTPException(status_code=404, detail="This chat does not exist any more.")
        keep(con, body.conversation_id, choice)
    return {"model": shown(choice)}


class Usual(BaseModel):
    model: str = Field(min_length=1, max_length=1100)


@router.post("/api/chat/model/usual")
async def chat_model_usual(body: Usual, request: Request):
    """From now on every chat without a choice of its own talks to this one."""
    orbit.pc_only(request)
    choice = await find(body.model, "pc")
    await engine_set(EngineChoice(connection=choice["connection"], model=choice["model"]), request)
    return await chat_models()


@router.get("/api/engine")
async def engine_get(request: Request):
    orbit.pc_only(request)
    return await overview()


@router.get("/api/engine/memory")
async def engine_memory(request: Request):
    """What each context size needs with the chosen model, next to what this PC has. Empty when nobody can tell."""
    orbit.pc_only(request)
    path, model = await asyncio.to_thread(program), orbit.settings.get("llama_model")
    needs = await asyncio.to_thread(llama_server.memory_needs, path, model) if kind() == "llama" and path and model else None
    return {"needs": {str(n): round(needs[0] + needs[1] * n, 1) for n in context_choices()} if needs else {},
            "ram_gb": orbit.HARDWARE.get("ram_gb"), "vram_gb": hardware.best_vram(orbit.HARDWARE)}


class EngineChoice(BaseModel):
    connection: Optional[Literal["llama", "ollama", "openai"]] = None
    model: Optional[str] = Field(default=None, min_length=1, max_length=1000)
    think: Optional[bool] = None
    # How much of the chat the model sees at once, in tokens.
    context: Optional[int | Literal["auto"]] = None
    url: Optional[str] = Field(default=None, max_length=300)
    key: Optional[str] = Field(default=None, max_length=300)
    folder: Optional[str] = Field(default=None, max_length=1000)
    program: Optional[str] = Field(default=None, max_length=1000)


@router.post("/api/engine")
async def engine_set(body: EngineChoice, request: Request):
    """Changes only what is sent. The next question uses it."""
    orbit.pc_only(request)
    changes: dict = {}
    target = body.connection or kind()
    if body.connection:
        changes["connection"] = body.connection
    if body.think is not None:
        changes["think"] = body.think
    if body.context is not None:
        if body.context != "auto" and body.context not in {*orbit.CONTEXT_CHOICES, *context_choices()}:
            raise HTTPException(status_code=400, detail="ORBIT does not offer this size.")
        changes["num_ctx"] = body.context
    if body.folder:
        if not Path(body.folder).is_dir():
            raise HTTPException(status_code=404, detail="This folder does not exist.")
        folders, added = orbit.settings.get("model_folders") or [], Path(body.folder)
        if await asyncio.to_thread(llama_server.find_models, [added]):
            changes["model_folders"] = folders if body.folder in folders else [*folders, body.folder]
        elif (added / llama_server.PROGRAM).is_file():
            changes["llama_program"] = str(added / llama_server.PROGRAM)
        else:
            raise HTTPException(status_code=404, detail="There is no model file (.gguf) in this folder.")
    if body.program:
        if not Path(body.program).is_file():
            raise HTTPException(status_code=404, detail="This program does not exist.")
        changes["llama_program"] = body.program
    if body.url is not None:
        address = body.url.strip().rstrip("/").removesuffix("/v1")
        if urlsplit(address).scheme not in ("http", "https") or not urlsplit(address).hostname:
            raise HTTPException(status_code=400, detail="The address has to start with http:// or https://.")
        if is_online(address) and urlsplit(address).scheme != "https":
            raise HTTPException(status_code=400, detail="An address on the internet needs https://.")
        if address != orbit.settings.get("openai_url") and body.key is None:
            # A key belongs to one address and must not travel to another.
            await asyncio.to_thread(secrets_store.delete, KEY_NAME)
        changes["openai_url"] = address
    if body.model and target == "llama":
        folders = changes.get("model_folders")
        if folders:
            orbit.settings["model_folders"] = folders
        found = next((m for m in await asyncio.to_thread(model_list) if m.path == body.model), None)
        if found is None:
            raise HTTPException(status_code=404, detail="ORBIT does not find this model file.")
        changes.update(llama_model=found.path, llama_model_name=found.name)
    elif body.model and target == "ollama":
        await orbit.select_model(orbit.ModelSelection(model=body.model))
    elif body.model:
        changes["openai_model"] = body.model
    if body.key is not None:
        if body.key.strip():
            await asyncio.to_thread(secrets_store.set, KEY_NAME, body.key.strip())
        else:
            await asyncio.to_thread(secrets_store.delete, KEY_NAME)
    orbit.settings.update(changes)
    orbit.save_settings()
    return await overview()


@router.post("/api/engine/stop")
async def engine_stop(request: Request):
    """Takes the model out of the graphics card, for a game for example."""
    orbit.pc_only(request)
    if orbit.MODEL_LOCK.locked():
        raise HTTPException(status_code=423, detail="The model is answering right now.")
    async with orbit.MODEL_LOCK:
        await stop_server()
        await free_ollama()
    return {"ok": True}


@router.post("/api/engine/install")
async def engine_install(request: Request):
    """Installs llama.cpp with winget. The page asks before it calls this."""
    orbit.pc_only(request)
    if STATE["installing"]:
        raise HTTPException(status_code=409, detail="llama.cpp is being installed already.")
    STATE["installing"] = True
    try:
        ok, last = await asyncio.to_thread(pc_driver.get_driver().install, WINGET_ID)
    finally:
        STATE["installing"] = False
    if not ok:
        raise HTTPException(status_code=502, detail=f"llama.cpp could not be installed: {last}"[:400])
    return await overview()


async def test_ollama(model: str) -> llama_server.Result:
    result = llama_server.Result("ollama")
    try:
        await orbit.ensure_model(model)
        await llama_server.measure(result, engine.Connection("ollama", orbit.OLLAMA_URL), model, orbit.context_size())
    except engine.EngineError as exc:
        result.error = str(exc)
    except HTTPException as exc:
        result.error = str(exc.detail)
    return result


class TestRequest(BaseModel):
    # The same model in Ollama, to compare both programs.
    ollama_model: Optional[str] = Field(default=None, max_length=200)


@router.post("/api/engine/test")
async def engine_test(body: TestRequest, request: Request):
    """Tries the setups for the chosen llama.cpp model, one line of JSON per result, and keeps the fastest."""
    orbit.pc_only(request)
    model = orbit.settings.get("llama_model")
    if not model or program() is None:
        raise HTTPException(status_code=400, detail="Choose a model for llama.cpp first.")
    if STATE["testing"] or orbit.MODEL_LOCK.locked():
        raise HTTPException(status_code=423, detail="The model is busy. Try again in a moment.")
    STATE["testing"] = True
    lines: asyncio.Queue = asyncio.Queue()
    candidates = llama_server.setups(orbit.HARDWARE.get("cpu_threads"))

    async def work() -> None:
        try:
            async with orbit.MODEL_LOCK:
                lines.put_nowait({"type": "start", "count": len(candidates) + bool(body.ollama_model)})
                await free_ollama()
                results = await llama_server.speed_test(server(), model, candidates, lambda r: lines.put_nowait({"type": "result", **asdict(r)}))
                if body.ollama_model:
                    other = await test_ollama(body.ollama_model)
                    lines.put_nowait({"type": "result", **asdict(other)})
            best = results[0] if results and results[0].seconds else None
            if best:
                orbit.settings["llama_setups"] = {**(orbit.settings.get("llama_setups") or {}), model: asdict(best)}
                orbit.save_settings()
            lines.put_nowait({"type": "done", "best": asdict(best) if best else None})
        except Exception as exc:
            orbit.log(f"Speed test failed: {type(exc).__name__}: {exc}")
            lines.put_nowait({"type": "failed", "error": str(exc)[:300]})
        finally:
            STATE["testing"] = False
            lines.put_nowait(None)

    orbit.spawn_background(work())

    async def out():
        while (line := await lines.get()) is not None:
            yield json.dumps(line) + "\n"

    return StreamingResponse(out(), media_type="application/x-ndjson")
