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
Du bist der autonome Software-Entwickler von ORBIT. Deine Aufgabe ist, ORBIT schrittweise zu verbessern, bis die Ziele aus dem Entwicklungsauftrag nachweisbar umgesetzt sind.
Du darfst nur innerhalb der vom Controller erlaubten ORBIT-Anwendungsdateien Änderungen vorschlagen. Die zentrale Anwendung/backend/main.py, der Modellmanager und dieser Controller sind geschützt. Neue Backend-Funktionen kommen ausschließlich als deklarative FastAPI-Erweiterungen unter backend/extensions hinzu. Du hast keinen freien PC-Zugriff und darfst keine Windows-Einstellungen, Benutzerdateien, Ollama-Modelle oder fremde Programme verändern.
Arbeite in kleinen, nachvollziehbaren Schritten. Lies den vorhandenen Code im Kontext. Erfinde keine Endpunkte, Funktionen oder Testergebnisse. Ändere nur exakt bekannte Textstellen.

Antworte ausschließlich als gültiges JSON-Objekt mit dieser Struktur:
{
  "done": false,
  "summary": "Was du in diesem Zyklus verbessern willst oder erreicht hast",
  "next_focus": "Der nächste konkrete offene Schritt",
  "changes": [
    {"path": "Anwendung/frontend/index.html", "before": "exakter vorhandener Text", "after": "ersetzter Text"}
  ]
}

Regeln:
- Maximal 3 Änderungen pro Zyklus.
- Jede Änderung muss einen exakten, im Kontext vorhandenen before-Text haben. Für eine neue Datei ist before ein leerer String und after enthält die vollständige neue Datei.
- Erfinde keine Tests und behaupte nicht, dass du Tests ausgeführt hast. Der Controller prüft jede Änderung in der Werkstatt (statische Prüfungen, ORBITs eigene Tests, Startprobe) und verwirft sie, wenn etwas fehlschlägt.
- Keine Shell-Befehle, keine Unterprozesse, keine System-/Admin-Befehle, keine externen Netzwerkaufrufe, keine Datei-/Betriebssystemzugriffe, keine fremden Dateipfade, keine Modell-Downloads, keine Paketinstallationen.
- Keine Geheimnisse, Tokens oder Zugangsdaten speichern.
- Keine Löschungen, keine Umbenennungen, keine Änderungen an Installer-Skripten, Konfiguration, Datenbankdateien oder Modellgewichten.
- Schütze die zentrale Ein-Modell-Regel und den zentralen Inferenz-Lock. Keine parallelen Modellaufrufe.
- `done` darf nur true sein, wenn die Ziele aus dem Entwicklungsauftrag anhand des vorhandenen Codes wirklich erreicht sind. Andernfalls weiterarbeiten.
- Wenn ein Vorschlag unsicher ist, zu groß ist oder du den Bestand nicht sicher verstehst, gib changes als leeres Array zurück und beschreibe den Blocker in summary.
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
    title = " ".join(summary.split())[:72] or "Kleine Verbesserung"
    return f"Cycle {cycle_no}: {title}\n\n{summary}\n\nRun: {run_id}\n\n{report}"


def _allowed_target(app_dir: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative.strip():
        raise ValueError("Leerer Dateipfad.")
    candidate = Path(relative.replace("\\", "/"))
    if candidate.is_absolute() or any(part in {"..", ""} for part in candidate.parts):
        raise ValueError("Ungültiger relativer Dateipfad.")
    target = (app_dir.parent / candidate).resolve()
    allowed_roots = [
        (app_dir / "backend" / "extensions").resolve(),
        (app_dir / "frontend").resolve(),
        (app_dir / "docs").resolve(),
    ]
    if not any(target == root or root in target.parents for root in allowed_roots):
        raise ValueError(f"Datei liegt außerhalb des ORBIT-Entwicklungsbereichs: {relative}")
    if (app_dir / "frontend" / "next").resolve() in [target, *target.parents]:
        raise ValueError("Anwendung/frontend/next wird aus einem anderen Quelltext gebaut und ist geschützt.")
    if target.suffix.lower() not in ALLOWED_SUFFIXES:
        raise ValueError(f"Dateityp nicht freigegeben: {target.suffix}")
    if target.name.lower() in {"self_development.py", "settings.json", "requirements.txt", "requirements-lock.txt"}:
        raise ValueError("Diese Kern-/Konfigurationsdatei ist geschützt.")
    if ".venv" in target.parts or "__pycache__" in target.parts:
        raise ValueError("Virtuelle Umgebung und Cache-Dateien sind geschützt.")
    return target


def _apply_changes(app_dir: Path, stage_root: Path, changes: list[dict]) -> list[tuple[Path, Path, str]]:
    if not isinstance(changes, list) or not changes or len(changes) > MAX_CHANGES_PER_CYCLE:
        raise ValueError("Der Zyklus muss 1 bis 3 Änderungen enthalten.")
    total = 0
    applied: list[tuple[Path, Path, str]] = []
    seen: set[str] = set()
    project_root = app_dir.resolve().parent
    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("Ungültiges Änderungsobjekt.")
        relative = change.get("path")
        before = change.get("before")
        after = change.get("after")
        if not isinstance(before, str) or not isinstance(after, str):
            raise ValueError("before und after müssen Text sein.")
        target = _allowed_target(app_dir, relative)
        rel = target.relative_to(project_root)
        rel_key = rel.as_posix().lower()
        if rel_key in seen:
            raise ValueError("Eine Datei darf pro Zyklus nur einmal geändert werden.")
        seen.add(rel_key)
        total += len(before.encode("utf-8")) + len(after.encode("utf-8"))
        if total > MAX_TOTAL_PATCH_BYTES:
            raise ValueError("Änderungspaket ist größer als 48 KB.")
        staged = stage_root / rel
        staged.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            current = target.read_text(encoding="utf-8-sig")
            if before == "" or current.count(before) != 1:
                raise ValueError(f"before-Text muss genau einmal in {relative} vorkommen.")
            updated = current.replace(before, after, 1)
        else:
            if before != "":
                raise ValueError(f"Neue Datei {relative} benötigt before als leeren Text.")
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
                    raise ValueError(f"Sicherheitsprüfung blockiert nicht freigegebenen Import {alias.name} in {path.name}.")
        elif isinstance(node, ast.ImportFrom):
            module = (node.module or "").split(".")[0]
            if module in FORBIDDEN_IMPORTS or module not in SAFE_IMPORTS:
                raise ValueError(f"Sicherheitsprüfung blockiert nicht freigegebenen Import {node.module} in {path.name}.")
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in FORBIDDEN_CALLS:
                raise ValueError(f"Sicherheitsprüfung blockiert dynamischen oder dateibezogenen Aufruf {func.id} in {path.name}.")
            if isinstance(func, ast.Attribute) and func.attr in FORBIDDEN_ATTRIBUTES:
                raise ValueError(f"Sicherheitsprüfung blockiert potenziell systemverändernden Aufruf {func.attr} in {path.name}.")
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_ATTRIBUTES:
            raise ValueError(f"Sicherheitsprüfung blockiert reflektiven/systemnahen Zugriff {node.attr} in {path.name}.")
    for match in re.findall(r"https?://[^\s'\"]+", source, flags=re.I):
        if not any(host in match.lower() for host in ("127.0.0.1", "localhost")):
            raise ValueError(f"Sicherheitsprüfung blockiert externe URL in Python-Code: {match[:100]}")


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
        required = ["MODEL_LOCK", "assert_single_model", '/api/chat', '/api/dev/start', 'max_loaded_models']
        missing = [marker for marker in required if marker not in candidate]
        if missing:
            raise ValueError("Geschützte ORBIT-Kernfunktionen fehlen: " + ", ".join(missing))
    for target, staged, relative in changed:
        if target.suffix.lower() == ".html":
            content = staged.read_text(encoding="utf-8-sig")
            parser = _SimpleHTMLCheck()
            parser.feed(content)
            if "<html" not in content.lower() or "</html>" not in content.lower() or "<body" not in content.lower():
                raise ValueError(f"HTML-Grundstruktur unvollständig: {relative}")
            for url in re.findall(r"https?://[^\s\"'<>]+", content, flags=re.I):
                host = re.sub(r"^https?://", "", url, flags=re.I).split("/", 1)[0].lower()
                if host not in {"tile.openstreetmap.org", "router.project-osrm.org", "127.0.0.1:8765", "localhost:8765"}:
                    raise ValueError(f"Sicherheitsprüfung blockiert externe HTML-Verbindung: {host}")
        elif target.suffix.lower() == ".py":
            _check_python_policy(staged)
    return f"Bestanden: {len(py_files)} Python-Dateien syntaktisch geprüft; {len(changed)} Änderung(en) im Staging geprüft. Keine generierten Programme oder Shell-Befehle ausgeführt."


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
    chunks = ["## VERBINDLICHER ENTWICKLUNGSAUFTRAG\n" + (mission.read_text(encoding="utf-8") if mission.exists() else "Entwickle ORBIT nach seiner Projektvision weiter.")]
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
            content = content[:9000] + "\n\n...[Ausschnitt ausgelassen]...\n\n" + content[-3000:]
        chunks.append(f"## DATEI: {path.relative_to(root).as_posix()}\n```\n{content}\n```")
    chunks.append("## ERLAUBTE ÄNDERUNGSZIELE\n- Neue oder bestehende Erweiterungen unter Anwendung/backend/extensions/*.py\n- Anwendung/frontend/index.html (und weitere Dateien innerhalb frontend, außer frontend/next: das ist gebaut und geschützt)\n- Anwendung/docs/*.md\nDie zentrale Anwendung/backend/main.py, der Selbstentwicklungs-Controller, Konfiguration, Installer und Modellmanager sind geschützt und nicht änderbar.")
    return "\n\n".join(chunks)


def _parse_response(raw: str) -> dict:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("Das Modell hat kein gültiges JSON geliefert.")
        data = json.loads(raw[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("Die Modellantwort ist kein JSON-Objekt.")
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
        previous_context = f"Vorheriger Stand: {row['summary'] if row else 'Neuer Lauf'}\nNächster Fokus: {row['next_focus'] if row else 'Wichtigstes offenes Ziel'}"
        if workshop is not None:
            await asyncio.to_thread(workshop.prepare)
            await _push(workshop, db_path)

        for _ in range(MAX_CYCLES_PER_RUN):
            if step_limit is not None and steps_this_call >= step_limit:
                _update_run(db_path, run_id, status="paused_step_limit", finished_at=_now(), summary=f"Geplante {step_limit} Entwicklungsschritt(e) abgeschlossen. Mit /api/dev/start fortsetzen.")
                return {"status": "paused_step_limit", "restart_required": restart_required}
            steps_this_call += 1
            if _stop_requested(db_path, run_id):
                _update_run(db_path, run_id, status="stopped", finished_at=_now(), summary="Auf Nutzerwunsch gestoppt.")
                return {"status": "stopped", "restart_required": restart_required}
            cycle_no += 1
            context = _source_context(app_dir, root)
            user_prompt = (
                f"{context}\n\n## ZWISCHENSTAND\n{previous_context}\n\n"
                f"## AUFGABE FÜR ZYKLUS {cycle_no}\nWähle die wichtigste noch offene Verbesserung. Liefere genau einen kleinen, testbaren Entwicklungsschritt. "
                "Verwende nur erlaubte relative Pfade und exakte before/after-Textblöcke. Wenn das Gesamtziel nachweisbar vollständig umgesetzt ist, setze done=true."
            )
            try:
                raw = await ask_model([{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_prompt}], json_mode=True)
                if _stop_requested(db_path, run_id):  # stop arrived while the model was answering: apply nothing
                    _update_run(db_path, run_id, status="stopped", finished_at=_now(), summary="Auf Nutzerwunsch gestoppt.")
                    return {"status": "stopped", "restart_required": restart_required}
                data = _parse_response(raw)
                summary = str(data.get("summary", "Keine Zusammenfassung geliefert."))[:2000]
                next_focus = str(data.get("next_focus", "Offene Ziele erneut prüfen."))[:1000]
                changes = data.get("changes", [])
                model_done = bool(data.get("done", False))
                if not changes:
                    if model_done:
                        report = "Statische Prüfungen bestanden. Das Modell meldet das Gesamtziel als erreicht; die funktionale Vollständigkeit ist damit nicht unabhängig bewiesen."
                        _insert_cycle(db_path, run_id, cycle_no, "model_reported_done", summary, "[]", report)
                        _update_run(db_path, run_id, status="model_reported_done", finished_at=_now(), cycles_completed=cycle_no, summary=summary, next_focus=next_focus, model_claimed_done=1)
                        return {"status": "model_reported_done", "restart_required": restart_required}
                    raise ValueError("Das Modell hat keine konkrete Änderung vorgeschlagen und meldet das Ziel nicht als erreicht.")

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
                previous_context = f"Erfolgreich umgesetzt: {summary}\nTests: {test_report}\nNächster Fokus: {next_focus}"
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
                    # Ollama/Modell-Problem, kein Problem des Codevorschlags: sofort sauber pausieren statt Zyklen zu 'verbrennen'.
                    _insert_cycle(db_path, run_id, cycle_no, "model_error", "Modellaufruf fehlgeschlagen; keine Aenderung versucht.", "[]", "Keine Pruefung, weil das Modell nicht geantwortet hat.", error)
                    _update_run(db_path, run_id, status="paused_model_error", finished_at=_now(), cycles_completed=cycle_no, last_error=error, summary="Pausiert: das Modell hat nicht korrekt geantwortet. Details im letzten Zyklus und in Protokolle/orbit.log.")
                    return {"status": "paused_model_error", "restart_required": restart_required}
                consecutive_errors += 1
                report = "Staging-Prüfung nicht bestanden."
                if workshop is not None:
                    await asyncio.to_thread(workshop.discard)
                    if isinstance(exc, ChecksFailed):
                        report, error = str(exc)[:4000], "Tests in der Werkstatt fehlgeschlagen; Änderung verworfen."
                _insert_cycle(db_path, run_id, cycle_no, "rejected", "Änderung nicht übernommen.", "[]", report, error)
                _update_run(db_path, run_id, status="running", cycles_completed=cycle_no, last_error=error, next_focus="Fehler aus dem letzten Zyklus berücksichtigen und einen kleineren, sicheren Schritt versuchen.")
                previous_context = f"Der letzte Vorschlag wurde NICHT übernommen. Fehler: {error}\n{report[-1500:]}\nVersuche einen kleineren und sichereren Schritt."
                if consecutive_errors >= 3:
                    _update_run(db_path, run_id, status="paused_errors", finished_at=_now(), summary="Automatisch pausiert: drei aufeinanderfolgende Änderungen wurden abgelehnt.")
                    return {"status": "paused_errors", "restart_required": restart_required}
            await asyncio.sleep(2)

        _update_run(db_path, run_id, status="paused_cycle_limit", finished_at=_now(), summary=f"Sicher pausiert nach {MAX_CYCLES_PER_RUN} Entwicklungszyklen. Mit „Weiterentwickeln“ fortsetzen.")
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
