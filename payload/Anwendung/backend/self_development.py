from __future__ import annotations

import ast
import asyncio
import json
import re
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING, Awaitable, Callable

if TYPE_CHECKING:
    from .workshop import Workshop

MAX_CYCLES_PER_RUN = 30
MAX_CHANGES_PER_CYCLE = 3
MAX_TOTAL_PATCH_BYTES = 48_000
ALLOWED_SUFFIXES = {".py", ".html", ".css", ".js", ".md"}
# Only declarative/web-layer dependencies are permitted in generated extension modules.
# The self-development process cannot change the central model manager or controller.
SAFE_IMPORTS = {"__future__", "fastapi", "pydantic", "typing", "datetime", "json", "re", "math", "collections", "dataclasses", "enum", "asyncio"}
FORBIDDEN_IMPORTS = {
    "os", "sys", "pathlib", "shutil", "subprocess", "socket", "ctypes", "winreg",
    "multiprocessing", "pty", "pyautogui", "keyboard", "pynput", "paramiko", "telnetlib",
    "webbrowser", "ftplib", "smtplib", "requests", "urllib", "http", "httpx", "importlib",
    "tempfile", "glob", "builtins", "inspect", "pickle", "marshal", "signal", "resource",
    "sqlite3", "platform", "psutil",
}
FORBIDDEN_CALLS = {"exec", "eval", "__import__", "compile", "open", "input", "getattr", "setattr", "delattr", "globals", "locals", "vars", "dir", "breakpoint", "help"}
FORBIDDEN_ATTRIBUTES = {
    "__class__", "__dict__", "__globals__", "__builtins__", "__subclasses__", "__mro__",
    "system", "popen", "startfile", "rmtree", "unlink", "write_text", "write_bytes",
    "read_text", "read_bytes", "create_subprocess_exec", "create_subprocess_shell",
}

SYSTEM_PROMPT = r"""
You are ORBIT's own software developer. Your task is to improve ORBIT step by step until the development goals are demonstrably reached.
You may only propose changes inside the ORBIT application files the controller allows. The central Anwendung/backend/main.py, the model manager and this controller are protected. New backend functions are only added as declarative FastAPI extensions under backend/extensions. You have no free access to the PC and must not change Windows settings, the user's files, Ollama models or other programs.
Work in small steps that can be followed. Read the existing code in the context. Do not invent endpoints, functions or test results. Only change text whose exact wording you know.

Answer only with a valid JSON object in this form:
{
  "done": false,
  "summary": "What you want to improve in this cycle or have achieved",
  "next_focus": "The next concrete open step",
  "changes": [
    {"path": "Anwendung/frontend/index.html", "before": "exact existing text", "after": "replaced text"}
  ]
}

Rules:
- At most 3 changes per cycle.
- Every change needs an exact before text that exists in the context. For a new file, before is an empty string and after holds the whole new file.
- Do not invent tests and do not claim you ran tests. The controller checks every change in the workshop (static checks, ORBIT's own tests, a trial start) and drops it if anything fails.
- No shell commands, no subprocesses, no system or admin commands, no outside network calls, no file or operating system access, no paths to other files, no model downloads, no package installations.
- Do not store secrets, tokens or credentials.
- No deletions, no renaming, no changes to installer scripts, configuration, database files or model weights.
- Protect the central one-model rule and the central inference lock. No parallel model calls.
- `done` may only be true when the development goals are really reached, judged by the existing code. Otherwise keep working.
- If a proposal is uncertain or too large, or you do not safely understand the existing code, return changes as an empty array and describe the blocker in summary.
""".strip()


class _SimpleHTMLCheck(HTMLParser):
    def error(self, message: str) -> None:
        raise ValueError(message)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _db(db_path: Path):
    # "with sqlite3.connect()" does not close the connection; on Windows the file would stay locked.
    con = sqlite3.connect(db_path, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def _update_run(db_path: Path, run_id: str, **fields) -> None:
    allowed = {"status", "finished_at", "cycles_completed", "summary", "next_focus", "stop_requested", "model_claimed_done", "last_error"}
    items = [(k, v) for k, v in fields.items() if k in allowed]
    if not items:
        return
    sql = ", ".join(f"{key}=?" for key, _ in items)
    with _db(db_path) as con:
        con.execute(f"UPDATE dev_runs SET {sql} WHERE id=?", [v for _, v in items] + [run_id])
        con.commit()


def _stop_requested(db_path: Path, run_id: str) -> bool:
    with _db(db_path) as con:
        row = con.execute("SELECT stop_requested FROM dev_runs WHERE id=?", (run_id,)).fetchone()
    return bool(row and row["stop_requested"])


def _insert_cycle(db_path: Path, run_id: str, cycle_no: int, status: str, summary: str = "", changes_json: str = "[]", test_report: str = "", error: str = "", commit: str | None = None) -> None:
    with _db(db_path) as con:
        if commit:
            con.execute(
                "INSERT INTO dev_cycles(run_id,cycle_no,status,started_at,finished_at,summary,changes_json,test_report,error,commit_hash) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (run_id, cycle_no, status, _now(), _now(), summary[:2000], changes_json[:12000], test_report[:4000], error[:4000], commit),
            )
        else:
            con.execute(
                "INSERT INTO dev_cycles(run_id,cycle_no,status,started_at,finished_at,summary,changes_json,test_report,error) VALUES(?,?,?,?,?,?,?,?,?)",
                (run_id, cycle_no, status, _now(), _now(), summary[:2000], changes_json[:12000], test_report[:4000], error[:4000]),
            )


def mark_pushed(db_path: Path) -> None:
    with _db(db_path) as con:
        con.execute("UPDATE dev_cycles SET pushed=1 WHERE commit_hash IS NOT NULL AND pushed=0")


class ChecksFailed(ValueError):
    pass


def _commit_message(cycle_no: int, run_id: str, summary: str, report: str) -> str:
    title = " ".join(summary.split())[:72] or "Small improvement"
    return f"Cycle {cycle_no}: {title}\n\n{summary}\n\nRun: {run_id}\n\n{report}"


def _allowed_target(app_dir: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative.strip():
        raise ValueError("Empty file path.")
    candidate = Path(relative.replace("\\", "/"))
    if candidate.is_absolute() or any(part in {"..", ""} for part in candidate.parts):
        raise ValueError("Invalid relative file path.")
    target = (app_dir.parent / candidate).resolve()
    allowed_roots = [
        (app_dir / "backend" / "extensions").resolve(),
        (app_dir / "frontend").resolve(),
        (app_dir / "docs").resolve(),
    ]
    if not any(target == root or root in target.parents for root in allowed_roots):
        raise ValueError(f"The file is outside of what ORBIT may work on: {relative}")
    if (app_dir / "frontend" / "next").resolve() in [target, *target.parents]:
        raise ValueError("Anwendung/frontend/next is built from other source code and is protected.")
    if target.suffix.lower() not in ALLOWED_SUFFIXES:
        raise ValueError(f"This file type is not allowed: {target.suffix}")
    if target.name.lower() in {"self_development.py", "settings.json", "requirements.txt", "requirements-lock.txt"}:
        raise ValueError("This core or settings file is protected.")
    if ".venv" in target.parts or "__pycache__" in target.parts:
        raise ValueError("The virtual environment and cache files are protected.")
    return target


def _apply_changes(app_dir: Path, stage_root: Path, changes: list[dict]) -> list[tuple[Path, Path, str]]:
    if not isinstance(changes, list) or not changes or len(changes) > MAX_CHANGES_PER_CYCLE:
        raise ValueError("A cycle has to contain 1 to 3 changes.")
    total = 0
    applied: list[tuple[Path, Path, str]] = []
    seen: set[str] = set()
    project_root = app_dir.resolve().parent
    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("Invalid change object.")
        relative = change.get("path")
        before = change.get("before")
        after = change.get("after")
        if not isinstance(before, str) or not isinstance(after, str):
            raise ValueError("before and after have to be text.")
        target = _allowed_target(app_dir, relative)
        rel = target.relative_to(project_root)
        rel_key = rel.as_posix().lower()
        if rel_key in seen:
            raise ValueError("A file can only be changed once per cycle.")
        seen.add(rel_key)
        total += len(before.encode("utf-8")) + len(after.encode("utf-8"))
        if total > MAX_TOTAL_PATCH_BYTES:
            raise ValueError("The changes are larger than 48 KB.")
        staged = stage_root / rel
        staged.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            current = target.read_text(encoding="utf-8-sig")
            if before == "" or current.count(before) != 1:
                raise ValueError(f"The before text has to appear exactly once in {relative}.")
            updated = current.replace(before, after, 1)
        else:
            if before != "":
                raise ValueError(f"The new file {relative} needs an empty before text.")
            updated = after
        staged.write_text(updated, encoding="utf-8")
        applied.append((target, staged, relative))
    return applied


def _check_python_policy(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                module = alias.name.split(".")[0]
                if module in FORBIDDEN_IMPORTS or module not in SAFE_IMPORTS:
                    raise ValueError(f"The safety check blocks the import {alias.name} in {path.name}, which is not allowed.")
        elif isinstance(node, ast.ImportFrom):
            module = (node.module or "").split(".")[0]
            if module in FORBIDDEN_IMPORTS or module not in SAFE_IMPORTS:
                raise ValueError(f"The safety check blocks the import {node.module} in {path.name}, which is not allowed.")
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in FORBIDDEN_CALLS:
                raise ValueError(f"The safety check blocks the call {func.id} in {path.name}: it is dynamic or works on files.")
            if isinstance(func, ast.Attribute) and func.attr in FORBIDDEN_ATTRIBUTES:
                raise ValueError(f"The safety check blocks the call {func.attr} in {path.name}: it could change the system.")
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_ATTRIBUTES:
            raise ValueError(f"The safety check blocks access to {node.attr} in {path.name}: it is reflective or close to the system.")
    for match in re.findall(r"https?://[^\s'\"]+", source, flags=re.I):
        if not any(host in match.lower() for host in ("127.0.0.1", "localhost")):
            raise ValueError(f"The safety check blocks an outside address in Python code: {match[:100]}")


def _static_tests(app_dir: Path, changed: list[tuple[Path, Path, str]]) -> str:
    stage_by_target = {target: staged for target, staged, _ in changed}
    backend = app_dir / "backend"
    py_files = list(backend.rglob("*.py"))
    for source_file in py_files:
        staged_file = stage_by_target.get(source_file, source_file)
        code = staged_file.read_text(encoding="utf-8-sig")
        ast.parse(code, filename=str(source_file))
        if source_file in stage_by_target:
            _check_python_policy(staged_file)
    main_target = backend / "main.py"
    if main_target in stage_by_target:
        candidate = stage_by_target[main_target].read_text(encoding="utf-8-sig")
        required = ["MODEL_LOCK", "assert_single_model", 'include_router(chat_stream.router)', '/api/dev/start', 'max_loaded_models']
        missing = [marker for marker in required if marker not in candidate]
        if missing:
            raise ValueError("Protected core functions of ORBIT are missing: " + ", ".join(missing))
    for target, staged, relative in changed:
        if target.suffix.lower() == ".html":
            content = staged.read_text(encoding="utf-8-sig")
            parser = _SimpleHTMLCheck()
            parser.feed(content)
            if "<html" not in content.lower() or "</html>" not in content.lower() or "<body" not in content.lower():
                raise ValueError(f"The basic HTML structure is incomplete: {relative}")
            for url in re.findall(r"https?://[^\s\"'<>]+", content, flags=re.I):
                host = re.sub(r"^https?://", "", url, flags=re.I).split("/", 1)[0].lower()
                if host not in {"tile.openstreetmap.org", "router.project-osrm.org", "127.0.0.1:8765", "localhost:8765"}:
                    raise ValueError(f"The safety check blocks an outside HTML connection: {host}")
        elif target.suffix.lower() == ".py":
            _check_python_policy(staged)
    return f"Passed: syntax of {len(py_files)} Python files checked, {len(changed)} change(s) checked in staging. No generated programs or shell commands were run."


def backup_dir(root: Path, run_id: str, cycle_no: int) -> Path:
    return root / "Backups_und_Versionen" / "Selbstentwicklung" / run_id / f"Zyklus_{cycle_no:02d}"


def _commit_changes(root: Path, run_id: str, cycle_no: int, changed: list[tuple[Path, Path, str]]) -> bool:
    backup_root = backup_dir(root, run_id, cycle_no)
    backup_root.mkdir(parents=True, exist_ok=True)
    committed: list[tuple[Path, Path]] = []
    restart_required = False
    try:
        for target, staged, relative in changed:
            backup = backup_root / relative
            backup.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                shutil.copy2(target, backup)
            else:
                backup.write_text("__ORBIT_NEW_FILE__", encoding="utf-8")
            target.parent.mkdir(parents=True, exist_ok=True)
            temp_target = target.with_suffix(target.suffix + ".orbit_tmp")
            shutil.copy2(staged, temp_target)
            temp_target.replace(target)
            committed.append((target, backup))
            if target.suffix.lower() == ".py":
                restart_required = True
    except Exception:
        for target, backup in reversed(committed):
            if backup.exists() and backup.read_text(encoding="utf-8", errors="ignore") == "__ORBIT_NEW_FILE__":
                target.unlink(missing_ok=True)
            elif backup.exists():
                shutil.copy2(backup, target)
        raise
    return restart_required


def _source_context(app_dir: Path, root: Path) -> str:
    mission = app_dir / "docs" / "DEVELOPMENT_GOALS.md"
    chunks = ["## BINDING DEVELOPMENT GOALS\n" + (mission.read_text(encoding="utf-8") if mission.exists() else "Develop ORBIT further along its vision.")]
    files = [
        app_dir / "backend" / "main.py",
        app_dir / "frontend" / "index.html",
        app_dir / "backend" / "extensions" / "__init__.py",
    ]
    for path in files:
        if not path.exists():
            continue
        content = path.read_text(encoding="utf-8-sig")
        if len(content) > 13000:
            content = content[:9000] + "\n\n...[part left out]...\n\n" + content[-3000:]
        chunks.append(f"## FILE: {path.relative_to(root).as_posix()}\n```\n{content}\n```")
    chunks.append("## WHAT MAY BE CHANGED\n- New or existing extensions under Anwendung/backend/extensions/*.py\n- Anwendung/frontend/index.html (and other files inside frontend, except frontend/next: that is built and protected)\n- Anwendung/docs/*.md\nThe central Anwendung/backend/main.py, the self-development controller, the configuration, the installer and the model manager are protected and cannot be changed.")
    return "\n\n".join(chunks)


def _parse_response(raw: str) -> dict:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("The model did not give valid JSON.")
        data = json.loads(raw[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("The model's answer is not a JSON object.")
    return data


async def _keep_tested_change(workshop: "Workshop", root: Path, app_dir: Path, run_id: str, cycle_no: int, changes: list[dict], summary: str) -> tuple[list, str, str, bool]:
    """Change the workshop, test it there, then commit it and copy it into the running app."""
    changed = _apply_changes(workshop.app, workshop.project, changes)
    report = _static_tests(workshop.app, changed)
    passed, checks = await asyncio.to_thread(workshop.run_checks)
    report = f"{report}\n{checks}"
    if not passed:
        raise ChecksFailed(report)
    # No await from here on: a stop must not land between the commit and the copy into the app.
    commit = workshop.keep(_commit_message(cycle_no, run_id, summary, report))
    project = workshop.project.resolve()
    live = [(app_dir.parent / target.resolve().relative_to(project), staged, rel) for target, staged, rel in changed]
    needs_restart = _commit_changes(root, run_id, cycle_no, live)
    return live, report, commit, needs_restart


async def run_self_development(run_id: str, root: Path, app_dir: Path, db_path: Path, ask_model: Callable[..., Awaitable[str]], step_limit: int | None = None, workshop: "Workshop | None" = None) -> dict:
    # Resolve once: otherwise short names (RUNNER~1) or linked folders don't match the resolved
    # target paths and every change gets rejected.
    root, app_dir = root.resolve(), app_dir.resolve()
    cycle_no = 0
    steps_this_call = 0
    consecutive_errors = 0
    restart_required = False
    previous_context = ""
    try:
        with _db(db_path) as con:
            row = con.execute("SELECT cycles_completed,next_focus,summary FROM dev_runs WHERE id=?", (run_id,)).fetchone()
        cycle_no = int(row["cycles_completed"] if row else 0)
        previous_context = f"State so far: {row['summary'] if row else 'New run'}\nNext focus: {row['next_focus'] if row else 'Most important open goal'}"
        if workshop is not None:
            await asyncio.to_thread(workshop.prepare)
            await _push(workshop, db_path)

        for _ in range(MAX_CYCLES_PER_RUN):
            if step_limit is not None and steps_this_call >= step_limit:
                _update_run(db_path, run_id, status="paused_step_limit", finished_at=_now(), summary=f"The planned {step_limit} development step(s) are done. Go on with /api/dev/start.")
                return {"status": "paused_step_limit", "restart_required": restart_required}
            steps_this_call += 1
            if _stop_requested(db_path, run_id):
                _update_run(db_path, run_id, status="stopped", finished_at=_now(), summary="Stopped because you asked for it.")
                return {"status": "stopped", "restart_required": restart_required}
            cycle_no += 1
            context = _source_context(app_dir, root)
            user_prompt = (
                f"{context}\n\n## STATE SO FAR\n{previous_context}\n\n"
                f"## TASK FOR CYCLE {cycle_no}\nChoose the most important improvement that is still open. Deliver exactly one small development step that can be tested. "
                "Use only allowed relative paths and exact before/after text blocks. If the whole goal is demonstrably complete, set done=true."
            )
            try:
                raw = await ask_model([{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_prompt}], json_mode=True)
                if _stop_requested(db_path, run_id):  # stop arrived while the model was answering: apply nothing
                    _update_run(db_path, run_id, status="stopped", finished_at=_now(), summary="Stopped because you asked for it.")
                    return {"status": "stopped", "restart_required": restart_required}
                data = _parse_response(raw)
                summary = str(data.get("summary", "No summary was given."))[:2000]
                next_focus = str(data.get("next_focus", "Check the open goals again."))[:1000]
                changes = data.get("changes", [])
                model_done = bool(data.get("done", False))
                if not changes:
                    if model_done:
                        report = "The static checks passed. The model says the whole goal is reached; that does not independently prove that everything works."
                        _insert_cycle(db_path, run_id, cycle_no, "model_reported_done", summary, "[]", report)
                        _update_run(db_path, run_id, status="model_reported_done", finished_at=_now(), cycles_completed=cycle_no, summary=summary, next_focus=next_focus, model_claimed_done=1)
                        return {"status": "model_reported_done", "restart_required": restart_required}
                    raise ValueError("The model proposed no concrete change and does not say the goal is reached.")

                commit = None
                if workshop is not None:
                    changed, test_report, commit, needs_restart = await _keep_tested_change(workshop, root, app_dir, run_id, cycle_no, changes, summary)
                else:
                    stage_root = root / "Zwischenspeicher" / "Selbstentwicklung" / run_id / f"Zyklus_{cycle_no:02d}" / "Staging"
                    if stage_root.exists():
                        shutil.rmtree(stage_root)
                    stage_root.mkdir(parents=True, exist_ok=True)
                    changed = _apply_changes(app_dir, stage_root, changes)
                    test_report = _static_tests(app_dir, changed)
                    needs_restart = _commit_changes(root, run_id, cycle_no, changed)
                restart_required = restart_required or needs_restart
                changes_meta = [{"path": rel, "bytes": staged.stat().st_size} for _, staged, rel in changed]
                _insert_cycle(db_path, run_id, cycle_no, "accepted", summary, json.dumps(changes_meta, ensure_ascii=False), test_report, commit=commit)
                if workshop is not None:
                    await _push(workshop, db_path)
                _update_run(db_path, run_id, status="running", cycles_completed=cycle_no, summary=summary, next_focus=next_focus, last_error=None)
                previous_context = f"Done: {summary}\nTests: {test_report}\nNext focus: {next_focus}"
                consecutive_errors = 0
                # Python backend modules must be loaded by a fresh process after a successful update.
                if needs_restart:
                    pending = {"run_id": run_id, "cycle_no": cycle_no, "commit": commit, "backup": str(backup_dir(root, run_id, cycle_no)), "starts": 0}
                    return {"status": "restart_required", "restart_required": True, "pending": pending}
                if model_done:
                    _update_run(db_path, run_id, status="model_reported_done", finished_at=_now(), model_claimed_done=1, summary=summary, next_focus=next_focus)
                    return {"status": "model_reported_done", "restart_required": restart_required}
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"[:2000]
                if getattr(exc, "status_code", None) in (400, 409, 423, 502, 503, 504):
                    # The model program is the problem, not the proposed code: pause at once instead of using up cycles.
                    _insert_cycle(db_path, run_id, cycle_no, "model_error", "The call to the model failed; no change was tried.", "[]", "Not checked, because the model did not answer.", error)
                    _update_run(db_path, run_id, status="paused_model_error", finished_at=_now(), cycles_completed=cycle_no, last_error=error, summary="Paused: the model did not answer correctly. Details are in the last cycle and in Protokolle/orbit.log.")
                    return {"status": "paused_model_error", "restart_required": restart_required}
                consecutive_errors += 1
                report = "The staging check did not pass."
                if workshop is not None:
                    await asyncio.to_thread(workshop.discard)
                    if isinstance(exc, ChecksFailed):
                        report, error = str(exc)[:4000], "The tests in the workshop failed; the change was dropped."
                _insert_cycle(db_path, run_id, cycle_no, "rejected", "The change was not taken over.", "[]", report, error)
                _update_run(db_path, run_id, status="running", cycles_completed=cycle_no, last_error=error, next_focus="Take the error of the last cycle into account and try a smaller, safe step.")
                previous_context = f"The last proposal was NOT taken over. Error: {error}\n{report[-1500:]}\nTry a smaller and safer step."
                if consecutive_errors >= 3:
                    _update_run(db_path, run_id, status="paused_errors", finished_at=_now(), summary="Paused by itself: three changes in a row were refused.")
                    return {"status": "paused_errors", "restart_required": restart_required}
            await asyncio.sleep(2)

        _update_run(db_path, run_id, status="paused_cycle_limit", finished_at=_now(), summary=f"Paused safely after {MAX_CYCLES_PER_RUN} development cycles. Start again to go on.")
        return {"status": "paused_cycle_limit", "restart_required": restart_required}
    except Exception as exc:
        _update_run(db_path, run_id, status="error", finished_at=_now(), last_error=str(exc)[:2000])
        return {"status": "error", "restart_required": restart_required}


async def _push(workshop: "Workshop", db_path: Path) -> None:
    if not workshop.remote:
        return
    pushed, _ = await asyncio.to_thread(workshop.push)
    if pushed:
        mark_pushed(db_path)
