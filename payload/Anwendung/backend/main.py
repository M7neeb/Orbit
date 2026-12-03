from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import guard, hardware, idle
from .workshop import Workshop

APP_DIR = Path(__file__).resolve().parents[1]
# The workshop's start probe runs a second ORBIT with its own data folder and settings.
ROOT = Path(os.environ.get("ORBIT_DATA_ROOT") or APP_DIR.parent)
CONFIG_PATH = Path(os.environ.get("ORBIT_CONFIG") or APP_DIR / "config" / "settings.json")
DB_PATH = ROOT / "Chats_und_Gedaechtnis" / "Datenbank" / "orbit.db"
FRONTEND = APP_DIR / "frontend"
OLLAMA_URL = "http://127.0.0.1:11434"
MODEL_LOCK = asyncio.Lock()  # One inference at a time, shared by chat and self-development.
BACKGROUND_TASKS: set[asyncio.Task] = set()
EXTENSION_ERRORS: list[str] = []
SCHEDULER: dict = {"task": None, "last": None}
STOP_REASON = {"status": "stopped", "summary": "Auf Nutzerwunsch gestoppt."}


DEFAULT_SETTINGS = {
    "app_name": "ORBIT", "ollama_url": OLLAMA_URL, "default_model": None, "advanced_model": None,
    "max_loaded_models": 1, "max_parallel_inference": 1, "num_ctx": "auto", "num_predict_chat": 4096,
    "num_predict_dev": 3072, "inference_timeout_s": 600, "auto_dev": True, "auto_dev_idle_min": 15, "dev_git_remote": None,
    "auto_update": True,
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
CONTEXT_CHOICES = (4096, 8192, 16384, 32768, 65536)
UNLOAD_TIMEOUT_S = 30
NUM_PREDICT_CHAT = int(settings.get("num_predict_chat", 4096))
NUM_PREDICT_DEV = int(settings.get("num_predict_dev", 3072))
INFERENCE_TIMEOUT_S = int(settings.get("inference_timeout_s", 600))
VERSION = "0.6.1"
WORKSHOP = Workshop(ROOT, APP_DIR, settings.get("dev_git_remote"))

app = FastAPI(title="ORBIT", version=VERSION, description="Lokaler ORBIT-Assistent mit kontrollierter Selbstentwicklung")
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
    con = sqlite3.connect(DB_PATH, timeout=30)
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
        try:
            con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(conversation_id UNINDEXED, role UNINDEXED, content, created_at UNINDEXED)")
        except sqlite3.OperationalError:
            pass


def save_message(conversation_id: str, role: str, content: str, model: Optional[str] = None) -> None:
    with db() as con:
        exists = con.execute("SELECT id FROM conversations WHERE id=?", (conversation_id,)).fetchone()
        if not exists:
            title = re.sub(r"\s+", " ", content).strip()[:70] or "Neuer Chat"
            con.execute("INSERT INTO conversations(id,title,created_at,updated_at) VALUES(?,?,?,?)", (conversation_id, title, now_iso(), now_iso()))
        con.execute("INSERT INTO messages(conversation_id,role,content,model,created_at) VALUES(?,?,?,?,?)", (conversation_id, role, content, model, now_iso()))
        con.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now_iso(), conversation_id))
        try:
            con.execute("INSERT INTO messages_fts(conversation_id,role,content,created_at) VALUES(?,?,?,?)", (conversation_id, role, content, now_iso()))
        except sqlite3.OperationalError:
            pass


async def ollama_get(path: str) -> dict:
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(f"{OLLAMA_URL}{path}")
            response.raise_for_status()
            return response.json()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Ollama ist nicht erreichbar ({OLLAMA_URL}): {type(exc).__name__}: {exc}")


async def installed_models() -> list[dict]:
    data = await ollama_get("/api/tags")
    return data.get("models", [])


async def loaded_models() -> list[dict]:
    data = await ollama_get("/api/ps")
    return data.get("models", [])


async def assert_single_model(model: str) -> None:
    active = await loaded_models()
    names = {str(item.get("name", "")) for item in active if item.get("name")}
    if len(names) > 1:
        raise HTTPException(status_code=409, detail=f"Sicherheitsstopp: Ollama meldet mehrere geladene Modelle: {', '.join(sorted(names))}")
    if names and names != {model}:
        raise HTTPException(status_code=409, detail=f"Sicherheitsstopp: '{next(iter(names))}' ist geladen, ORBIT benötigt aber '{model}'. Bitte das andere Modell erst entladen.")


async def unload_model(name: str) -> None:
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(f"{OLLAMA_URL}/api/generate", json={"model": name, "keep_alive": 0})
            response.raise_for_status()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Modell '{name}' konnte nicht entladen werden: {type(exc).__name__}: {exc}")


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
        raise HTTPException(status_code=409, detail=f"Ein anderes Programm hat das Modell '{name}' geladen. ORBIT benutzt nur ein Modell gleichzeitig. Beende es mit dem Befehl 'ollama stop {name}' oder warte, bis Ollama es entlädt.")
    started = time.monotonic()
    for name in sorted(others):
        await unload_model(name)
    while True:
        still = {str(m.get("name")) for m in await loaded_models()} & others
        if not still:
            break
        if time.monotonic() - started > UNLOAD_TIMEOUT_S:
            raise HTTPException(status_code=409, detail=f"Modellwechsel abgebrochen: '{sorted(still)[0]}' ist nach {UNLOAD_TIMEOUT_S} Sekunden noch geladen.")
        await asyncio.sleep(0.5)
    log(f"Modellwechsel: {', '.join(sorted(others))} entladen nach {time.monotonic() - started:.1f}s, jetzt {model}")


async def _stream_chat(payload: dict) -> str:
    """Stream the answer from Ollama so a slow model never looks like a silent 15-minute hang."""
    parts: list[str] = []
    done_reason = ""
    timeout = httpx.Timeout(300.0, connect=10.0)  # 300 s without a single byte counts as an error (prefill of large prompts)
    async with httpx.AsyncClient(timeout=timeout) as client:
        async with client.stream("POST", f"{OLLAMA_URL}/api/chat", json=payload) as response:
            if response.status_code >= 400:
                body = (await response.aread()).decode("utf-8", "replace")[:1200]
                raise HTTPException(status_code=502, detail=f"Ollama-Fehler (HTTP {response.status_code}): {body}")
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if chunk.get("error"):
                    raise HTTPException(status_code=502, detail=f"Ollama-Fehler: {str(chunk['error'])[:1200]}")
                parts.append(str(chunk.get("message", {}).get("content", "")))
                if chunk.get("done"):
                    done_reason = str(chunk.get("done_reason", ""))
    text = "".join(parts).strip()
    if done_reason == "length" and payload.get("format") == "json":
        raise HTTPException(status_code=502, detail="Die Modellantwort wurde wegen der Laengenbegrenzung abgeschnitten (kein vollstaendiges JSON).")
    return text


async def ask_ollama(messages: list[dict], *, json_mode: bool = False, fail_if_busy: bool = False, model: Optional[str] = None) -> str:
    """The only inference gateway. Chat and the self-developer share MODEL_LOCK."""
    model = model or settings.get("default_model")
    if not model:
        raise HTTPException(status_code=400, detail="Kein Standardmodell ausgewählt. Bitte zuerst im Modellbereich ein lokales Modell setzen.")
    if fail_if_busy and MODEL_LOCK.locked():
        raise HTTPException(status_code=423, detail="Das Modell wird gerade von der Selbstentwicklung benutzt. Bitte erst stoppen (Dashboard oder /api/dev/stop) oder warten.")
    async with MODEL_LOCK:
        await ensure_model(model)
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            "keep_alive": "5m",
            "options": {
                "temperature": 0.2 if json_mode else 0.65,
                "num_ctx": context_size(),
                "num_predict": NUM_PREDICT_DEV if json_mode else NUM_PREDICT_CHAT,
            },
        }
        if json_mode:
            payload["format"] = "json"
        started = time.monotonic()
        try:
            text = await asyncio.wait_for(_stream_chat(payload), timeout=INFERENCE_TIMEOUT_S)
        except HTTPException as exc:
            log(f"Ollama-Fehler {exc.status_code}: {exc.detail}")
            raise
        except asyncio.TimeoutError:
            log(f"Zeitlimit {INFERENCE_TIMEOUT_S}s ueberschritten")
            raise HTTPException(status_code=504, detail=f"Ollama hat nicht innerhalb von {INFERENCE_TIMEOUT_S} Sekunden fertig geantwortet. Die Anfrage wurde abgebrochen.")
        except Exception as exc:
            # Wichtig: type(exc).__name__ ausgeben - manche httpx-Fehler (z. B. ReadTimeout) haben einen LEEREN Text.
            detail = f"Anfrage an Ollama fehlgeschlagen: {type(exc).__name__}: {exc!r}"
            log(detail)
            raise HTTPException(status_code=503, detail=detail)
        log(f"Inferenz ok: {len(text)} Zeichen in {time.monotonic() - started:.1f}s (json={json_mode})")
        await assert_single_model(model)
        return text


def check_last_change() -> Optional[dict]:
    """A start that gets this far means the last self-made change is fine; guard.py may have undone one."""
    guard.pending_path(ROOT).unlink(missing_ok=True)
    marker = guard.rolled_back_path(ROOT)
    if not marker.exists():
        return None
    info = json.loads(marker.read_text(encoding="utf-8"))
    marker.unlink()
    reason = "ORBIT startete mit dieser Änderung nicht; die vorherige Fassung wurde automatisch wiederhergestellt."
    with db() as con:
        con.execute("UPDATE dev_cycles SET status='rolled_back', error=? WHERE run_id=? AND cycle_no=?", (reason, info.get("run_id"), info.get("cycle_no")))
        con.execute("UPDATE dev_runs SET status='paused_rolled_back', finished_at=?, summary=? WHERE id=?", (now_iso(), f"Zyklus {info.get('cycle_no')} zurückgenommen: {reason}", info.get("run_id")))
    log(f"Selbstaenderung aus Zyklus {info.get('cycle_no')} zurueckgenommen: {', '.join(info.get('restored', []))}")
    return info


async def revert_in_workshop(commit: str) -> None:
    from .self_development import mark_pushed
    try:
        await asyncio.to_thread(WORKSHOP.revert, commit, "ORBIT did not start with this change")
        pushed, _ = await asyncio.to_thread(WORKSHOP.push)
        if pushed:
            mark_pushed(DB_PATH)
    except Exception as exc:
        log(f"Zuruecknahme in der Werkstatt fehlgeschlagen: {type(exc).__name__}: {exc}")


@app.on_event("startup")
async def startup() -> None:
    init_db()
    rolled_back = check_last_change()
    if rolled_back and rolled_back.get("commit") and WORKSHOP.git_exe:
        spawn_background(revert_in_workshop(rolled_back["commit"]))
    # Recover an interrupted autonomous run after an intentional code-reload or restart.
    with db() as con:
        # A run still 'running' at startup was ended from outside (window closed, Stop_ORBIT, crash): do NOT resume it.
        con.execute("UPDATE dev_runs SET status='paused_after_restart', finished_at=?, last_error='ORBIT wurde beendet, waehrend die Entwicklung lief. Mit Entwickle dich selbst oder /api/dev/start fortsetzen.' WHERE status='running'", (now_iso(),))
        # Only a restart that ORBIT triggered itself after a checked change ('restarting') resumes automatically.
        resume = con.execute("SELECT id FROM dev_runs WHERE status='restarting' AND stop_requested=0 ORDER BY started_at DESC LIMIT 1").fetchone()
        if resume:
            con.execute("UPDATE dev_runs SET status='running', finished_at=NULL WHERE id=?", (resume['id'],))
    load_extensions()
    if resume:
        spawn_dev_task(str(resume['id']))
    SCHEDULER["task"] = asyncio.create_task(idle_scheduler())


OTHER_TASKS: set[asyncio.Task] = set()


def spawn_background(coro) -> None:
    task = asyncio.create_task(coro)
    OTHER_TASKS.add(task)
    task.add_done_callback(OTHER_TASKS.discard)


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
            log(f"Erweiterung {path.name} defekt, uebersprungen und deaktiviert: {type(exc).__name__}: {exc}")
            try:
                path.rename(path.with_suffix(".py.defekt"))
            except Exception:
                pass


@app.get("/")
async def home():
    return FileResponse(FRONTEND / "index.html")


def gpu_share(loaded: dict) -> Optional[float]:
    size, vram = loaded.get("size"), loaded.get("size_vram")
    if not size or vram is None:
        return None
    return round(vram / size, 2)


async def find_problems() -> list[dict]:
    """What currently stops or slows ORBIT down, each with a concrete fix."""
    try:
        await ollama_get("/api/version")
    except HTTPException:
        return [{"code": "ollama_offline", "level": "error", "text": "Ollama läuft nicht.", "fix": "Ollama über das Startmenü starten und die Seite neu laden."}]
    if not settings.get("default_model"):
        return [{"code": "no_model", "level": "error", "text": "Es ist noch kein Modell ausgewählt.", "fix": "Unter Einstellungen ein installiertes Modell wählen."}]
    problems = []
    if not WORKSHOP.git_exe:
        problems.append({"code": "git_missing", "level": "warning", "text": "Git fehlt, deshalb kann ORBIT sich nicht selbst weiterentwickeln.", "fix": "INSTALL-ORBIT.bat erneut ausführen oder im Terminal 'winget install Git.Git' eingeben, danach ORBIT neu starten."})
    names = {m.get("name") for m in await installed_models()}
    for key, label in (("default_model", "Standardmodell"), ("advanced_model", "Zusatzmodell")):
        wanted = settings.get(key)
        if wanted and wanted not in names:
            problems.append({"code": f"{key}_missing", "level": "error", "text": f"Das {label} '{wanted}' ist in Ollama nicht installiert.", "fix": f"Mit 'ollama pull {wanted}' installieren oder unter Einstellungen ein anderes wählen."})
    for item in await loaded_models():
        name = str(item.get("name"))
        if name not in own_models():
            problems.append({"code": "foreign_model", "level": "warning", "text": f"Ein anderes Programm hat das Modell '{name}' geladen.", "fix": f"Mit 'ollama stop {name}' beenden, sonst wartet ORBIT, bis es entladen ist."})
        share = gpu_share(item)
        if share is not None and share < 0.95:
            problems.append({"code": "model_on_cpu", "level": "warning", "text": f"'{name}' liegt nur zu {round(share * 100)} % im Grafikspeicher und antwortet deshalb langsam.", "fix": "Unter Einstellungen ein kleineres Kontextfenster oder ein kleineres Modell wählen."})
    return problems


@app.get("/api/health")
async def health():
    result = {"app": "online", "version": VERSION, "ollama": "offline", "root": str(ROOT), "default_model": settings.get("default_model"), "advanced_model": settings.get("advanced_model"), "max_loaded_models": 1, "extension_errors": EXTENSION_ERRORS}
    try:
        result["problems"] = await find_problems()
    except HTTPException as exc:
        result["problems"] = [{"code": "check_failed", "level": "warning", "text": "Ollama-Status konnte nicht vollständig geprüft werden.", "fix": str(exc.detail)}]
    if not any(p["code"] == "ollama_offline" for p in result["problems"]):
        result["ollama"] = "online"
    return result


@app.get("/api/models")
async def models():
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
        raise HTTPException(status_code=404, detail="Dieses Modell ist nicht lokal in Ollama installiert.")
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
            raise HTTPException(status_code=404, detail="Dieses Modell ist nicht lokal in Ollama installiert.")
        if body.model == settings.get("default_model"):
            raise HTTPException(status_code=400, detail="Das Zusatzmodell muss sich vom Standardmodell unterscheiden.")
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
        raise HTTPException(status_code=400, detail=f"Erlaubt sind 'auto' oder {', '.join(map(str, CONTEXT_CHOICES))}.")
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


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    conversation_id: Optional[str] = None


SELF_DEV_COMMANDS = ("entwickle dich selbst", "entwickle dich selbstständig", "entwickle dich", "weiterentwickeln", "setze deine selbstentwicklung fort", "verbessere dich selbst", "mach weiter mit deiner entwicklung")


def is_self_dev_command(message: str) -> bool:
    lower = re.sub(r"\s+", " ", message.lower()).strip()
    # Only short, clear commands: an ordinary sentence that happens to contain 'weiterentwickeln' starts nothing.
    return len(lower) <= 60 and any(command in lower for command in SELF_DEV_COMMANDS)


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
        con.execute("INSERT INTO dev_runs(id,status,started_at,summary,next_focus,started_by) VALUES(?,?,?,?,?,?)", (run_id, "running", now_iso(), "Selbstentwicklung gestartet.", "Lies den Entwicklungsauftrag und beginne beim wichtigsten offenen Ziel.", started_by))
    return run_id


def require_git() -> None:
    if not WORKSHOP.git_exe:
        raise HTTPException(status_code=400, detail="Git fehlt. INSTALL-ORBIT.bat erneut ausführen oder 'winget install Git.Git' eingeben und ORBIT neu starten.")


async def ask_dev_model(messages: list[dict], *, json_mode: bool = False, fail_if_busy: bool = False) -> str:
    return await ask_ollama(messages, json_mode=json_mode, fail_if_busy=fail_if_busy, model=dev_model())


async def _run_dev_and_restart(run_id: str, step_limit: Optional[int] = None) -> None:
    from .self_development import run_self_development
    try:
        while True:
            result = await run_self_development(run_id, ROOT, APP_DIR, DB_PATH, ask_dev_model, step_limit, workshop=WORKSHOP)
            log(f"Entwicklungslauf {run_id}: {result.get('status')}")
            if result.get("restart_required"):
                if result.get("pending"):
                    pending = guard.pending_path(ROOT)
                    pending.parent.mkdir(parents=True, exist_ok=True)
                    pending.write_text(json.dumps(result["pending"]), encoding="utf-8")
                with db() as con:
                    con.execute("UPDATE dev_runs SET status='restarting' WHERE id=? AND stop_requested=0", (run_id,))
                flag = ROOT / "Zwischenspeicher" / "ORBIT_RESTART.flag"
                flag.parent.mkdir(parents=True, exist_ok=True)
                flag.write_text("Gepruefte ORBIT-Backend-Aenderung uebernommen. Automatischer Neustart und Fortsetzung.\n", encoding="utf-8")
                await asyncio.sleep(2)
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
        STOP_REASON.update(status="stopped", summary="Auf Nutzerwunsch gestoppt.")
        with db() as con:
            con.execute("UPDATE dev_runs SET status=?, finished_at=?, summary=? WHERE id=?", (reason["status"], now_iso(), reason["summary"], run_id))
        log(f"Entwicklungslauf {run_id}: {reason['status']}")
        raise
    except Exception as exc:  # nie still sterben
        with db() as con:
            con.execute("UPDATE dev_runs SET status='error', finished_at=?, last_error=? WHERE id=?", (now_iso(), f"{type(exc).__name__}: {exc}"[:2000], run_id))
        log(f"Entwicklungslauf {run_id} Fehler: {type(exc).__name__}: {exc}")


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


USER_BACK_SUMMARY = "Pausiert, weil du wieder am PC bist. ORBIT macht weiter, sobald der PC wieder ruht."


async def auto_dev_ready() -> bool:
    if not settings.get("default_model") or not WORKSHOP.git_exe:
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
        log(f"PC ruht seit {round(state['idle_s'] / 60)} min: Selbstentwicklung {run_id} gestartet")
    elif action == "stop":
        await pause_dev("paused_user_back", USER_BACK_SUMMARY)
    return action


async def idle_scheduler() -> None:
    while True:
        await asyncio.sleep(max(1, int(settings.get("auto_dev_check_s", 30))))
        try:
            await scheduler_step()
        except Exception as exc:  # the scheduler must keep running
            log(f"Ruhezeit-Pruefung fehlgeschlagen: {type(exc).__name__}: {exc}")


@app.post("/api/chat")
async def chat(body: ChatRequest):
    conversation_id = body.conversation_id or "main"
    model = settings.get("default_model")
    save_message(conversation_id, "user", body.message, model)
    if is_self_dev_command(body.message):
        if model and not WORKSHOP.git_exe:
            answer = "Für die Selbstentwicklung fehlt Git. Bitte INSTALL-ORBIT.bat erneut ausführen oder im Terminal 'winget install Git.Git' eingeben und ORBIT neu starten."
            save_message(conversation_id, "assistant", answer, model)
            return {"conversation_id": conversation_id, "model": model, "response": answer, "self_development_started": False}
        if not model:
            answer = "Bitte wähle zuerst unter Einstellungen ein lokal installiertes Ollama-Modell aus. Danach reicht der Befehl ‚Entwickle dich selbst‘."
            save_message(conversation_id, "assistant", answer, model)
            return {"conversation_id": conversation_id, "model": model, "response": answer, "self_development_started": False}
        run_id = create_dev_run()
        with db() as con:
            state = con.execute("SELECT status FROM dev_runs WHERE id=?", (run_id,)).fetchone()
        if state and state["status"] == "running" and not dev_task_alive():
            spawn_dev_task(run_id)
        answer = f"Selbstentwicklung wurde gestartet oder fortgesetzt. Lauf-ID: {run_id}. ORBIT plant Änderungen, prüft sie im Entwicklungsbereich und übernimmt nur bestandene Änderungen. Du kannst den Fortschritt im Bereich „Selbstentwicklung“ beobachten und dort jederzeit stoppen."
        save_message(conversation_id, "assistant", answer, model)
        return {"conversation_id": conversation_id, "model": model, "response": answer, "self_development_started": True, "run_id": run_id}

    with db() as con:
        rows = con.execute("SELECT role,content FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT 20", (conversation_id,)).fetchall()
    history = [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]
    system = {
        "role": "system",
        "content": (
            "Du bist ORBIT, ein lokaler persönlicher KI-Assistent. Antworte auf Deutsch, klar und praktisch. "
            "Du darfst innerhalb der ORBIT-Anwendung an Verbesserungen arbeiten. Für den vollständigen autonomen Entwicklungszyklus "
            "muss der Nutzer die Funktion mit der Nachricht 'Entwickle dich selbst' starten. Behaupte niemals, dass Änderungen ausgeführt wurden, "
            "wenn sie nicht im Entwicklungsprotokoll stehen. Du hast keinen freien Zugriff auf Windows oder beliebige Dateien."
        ),
    }
    if idle_run_active():
        # The user is back: work done at night must never make them wait.
        await pause_dev("paused_user_back", USER_BACK_SUMMARY)
    answer = await ask_ollama([system, *history], fail_if_busy=True)
    save_message(conversation_id, "assistant", answer, model)
    return {"conversation_id": conversation_id, "model": model, "response": answer}


@app.get("/api/history")
async def history(conversation_id: str = "main", limit: int = 100):
    limit = max(1, min(int(limit), 500))
    with db() as con:
        rows = con.execute("SELECT role,content,model,created_at FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?", (conversation_id, limit)).fetchall()
    return {"messages": [dict(r) for r in reversed(rows)]}


@app.get("/api/conversations")
async def conversations():
    with db() as con:
        rows = con.execute("SELECT id,title,created_at,updated_at FROM conversations ORDER BY updated_at DESC LIMIT 100").fetchall()
    return {"conversations": [dict(r) for r in rows]}


@app.get("/api/memory/search")
async def memory_search(q: str = ""):
    q = q.strip()
    if not q:
        return {"results": []}
    with db() as con:
        try:
            rows = con.execute("SELECT conversation_id,role,content,created_at FROM messages_fts WHERE messages_fts MATCH ? ORDER BY rowid DESC LIMIT 50", (q,)).fetchall()
        except sqlite3.OperationalError:
            rows = con.execute("SELECT conversation_id,role,content,created_at FROM messages WHERE content LIKE ? ORDER BY id DESC LIMIT 50", (f"%{q}%",)).fetchall()
    return {"results": [dict(r) for r in rows]}


@app.get("/api/projects")
async def projects():
    result = []
    buckets = [(ROOT / "Zwischenspeicher" / "Aktive_Projekte", "in_progress"), (ROOT / "Zwischenspeicher" / "Unterbrochene_Projekte", "paused"), (ROOT / "Projekte_Fertig", "finished")]
    for bucket, status in buckets:
        if bucket.exists():
            for path in bucket.iterdir():
                if path.is_dir():
                    result.append({"name": path.name, "status": status})
    return {"projects": result}


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@app.post("/api/projects")
async def create_project(body: ProjectCreate):
    safe = re.sub(r"[^A-Za-z0-9ÄÖÜäöüß _.-]", "", body.name).strip(" .")
    if not safe:
        raise HTTPException(status_code=400, detail="Ungültiger Projektname.")
    path = ROOT / "Zwischenspeicher" / "Aktive_Projekte" / safe
    if path.exists():
        raise HTTPException(status_code=409, detail="Das Projekt existiert bereits.")
    for name in ["Quellcode", "Dokumentation", "Tests", "Ergebnisse", "Protokolle"]:
        (path / name).mkdir(parents=True, exist_ok=True)
    status = {"project_name": safe, "status": "in_progress", "completed_steps": [], "open_tasks": [], "known_errors": [], "last_checkpoint": now_iso(), "next_step": "Projektanforderungen festlegen", "tests_passed": False, "completion_verified": False}
    (path / "Projektstatus.json").write_text(json.dumps(status, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "project": safe}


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
    if body.auto_dev is not None:
        settings["auto_dev"] = body.auto_dev
    if body.idle_minutes is not None:
        settings["auto_dev_idle_min"] = body.idle_minutes
    if "git_remote" in body.model_fields_set:
        remote = (body.git_remote or "").strip() or None
        if remote and not (remote.startswith(("https://", "git@")) or Path(remote).is_dir()):
            raise HTTPException(status_code=400, detail="Bitte eine GitHub-Adresse wie https://github.com/name/Orbit.git eingeben.")
        changed = settings.get("dev_git_remote") != remote
        settings["dev_git_remote"] = remote
        WORKSHOP.remote = remote
        if changed and remote and WORKSHOP.git_exe and not dev_task_alive():
            spawn_background(prepare_workshop())  # GitHub_Anmelden.bat needs the workshop to exist
    save_settings()
    return {"ok": True, **selfdev_info()}


async def prepare_workshop() -> None:
    try:
        log(await asyncio.to_thread(WORKSHOP.prepare))
    except Exception as exc:
        log(f"Werkstatt konnte nicht vorbereitet werden: {type(exc).__name__}: {exc}")


def selfdev_info() -> dict:
    return {
        "auto_dev": bool(settings.get("auto_dev", True)), "idle_minutes": int(settings.get("auto_dev_idle_min", 15)),
        "git_remote": settings.get("dev_git_remote"), "git": bool(WORKSHOP.git_exe), "idle_supported": idle.idle_state()["idle_s"] is not None,
    }


class DevStart(BaseModel):
    steps: Optional[int] = Field(default=None, ge=1, le=30, description="Anzahl Entwicklungsschritte. 1 = genau ein kleiner Testschritt.")


@app.post("/api/dev/start")
async def dev_start(body: Optional[DevStart] = None):
    if not settings.get("default_model"):
        raise HTTPException(status_code=400, detail="Bitte zuerst unter Einstellungen ein lokal installiertes Modell auswählen.")
    require_git()
    if dev_task_alive():
        with db() as con:
            row = con.execute("SELECT id FROM dev_runs WHERE status='running' ORDER BY started_at DESC LIMIT 1").fetchone()
        return {"ok": True, "run_id": row["id"] if row else None, "message": "Die Selbstentwicklung läuft bereits."}
    run_id = create_dev_run()
    with db() as con:
        con.execute("UPDATE dev_runs SET status='running',finished_at=NULL,stop_requested=0,last_error=NULL WHERE id=?", (run_id,))
    spawn_dev_task(run_id, body.steps if body else None)
    log(f"Entwicklungslauf {run_id} gestartet (steps={body.steps if body else None})")
    return {"ok": True, "run_id": run_id, "steps": body.steps if body else None}


@app.post("/api/dev/stop")
async def dev_stop():
    with db() as con:
        row = con.execute("SELECT id FROM dev_runs WHERE status IN ('running','restarting') ORDER BY started_at DESC LIMIT 1").fetchone()
        if not row:
            return {"ok": True, "message": "Kein aktiver Entwicklungsprozess."}
        con.execute("UPDATE dev_runs SET stop_requested=1 WHERE id=?", (row["id"],))
    cancelled = False
    for task in list(BACKGROUND_TASKS):
        if not task.done():
            task.cancel()  # also cancels a running model request
            cancelled = True
    if not cancelled:
        # No background task left, but the database still says 'running': fix the state.
        with db() as con:
            con.execute("UPDATE dev_runs SET status='stopped', finished_at=?, summary='Auf Nutzerwunsch gestoppt.' WHERE id=?", (now_iso(), row["id"]))
    log("Stopp angefordert")
    return {"ok": True, "message": "Stopp ausgeführt. Eine laufende Modellanfrage wurde abgebrochen."}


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
    return {**{k: v for k, v in UPDATE.items() if k != "reported_at"}, "current": VERSION, "desktop": recent,
            "auto_update": bool(settings.get("auto_update", True)), "idle_s": (SCHEDULER["last"] or {}).get("idle_s"),
            "dev_active": dev_active}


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
    if not UPDATE["available"]:
        raise HTTPException(status_code=409, detail="Es ist kein Update verfügbar.")
    UPDATE["install_requested"] = True
    log(f"Update auf {UPDATE['version']} angefordert")
    return {"ok": True, "version": UPDATE["version"]}


class UpdateSettings(BaseModel):
    auto_update: bool


@app.post("/api/settings/update")
async def select_update(body: UpdateSettings):
    settings["auto_update"] = body.auto_update
    save_settings()
    return {"ok": True, "auto_update": body.auto_update}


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
        result["answer"] = await ask_ollama([{"role": "user", "content": "Antworte nur mit dem Wort: bereit"}], fail_if_busy=True)
        result["seconds"] = round(time.monotonic() - started, 1)
        result["ok"] = True
    except HTTPException as exc:
        result["ok"] = False
        result["error"] = f"HTTP {exc.status_code}: {exc.detail}"
    return result
