"""Skills: folders with a SKILL.md, the format Claude and Codex use. ORBIT reads them, checks them and
says plainly what each one may do before it is installed."""
from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
from typing import Optional

import yaml

MAX_SKILL_MD = 100_000
MAX_FOLDER = 20_000_000
MAX_FILES = 500
MAX_REF = 200_000
SCRIPT_SECONDS = 60
MAX_OUTPUT = 20_000
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
HOST = re.compile(r"^[a-z0-9.-]+(:\d{1,5})?$")
HEADER = re.compile(r"^[A-Za-z0-9-]{1,40}$")
SECRET_NAME = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
SCRIPT_KINDS = (".py", ".ps1", ".js")
READABLE = ("references", "assets")
NO_RIGHTS = {"hosts": [], "secrets": [], "scripts": False}


class SkillError(Exception):
    pass


def _front_matter(text: str) -> tuple[dict, str]:
    text = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        raise SkillError("Die SKILL.md hat keine Kopfzeilen (Name und Beschreibung zwischen ---).")
    end = next((n for n in range(1, len(lines)) if lines[n].strip() == "---"), None)
    if end is None:
        raise SkillError("Die SKILL.md hat keine Kopfzeilen (Name und Beschreibung zwischen ---).")
    try:
        data = yaml.safe_load("\n".join(lines[1:end]))
    except yaml.YAMLError:
        raise SkillError("Die Kopfzeilen der SKILL.md lassen sich nicht lesen.") from None
    if not isinstance(data, dict):
        raise SkillError("Die SKILL.md hat keine Kopfzeilen (Name und Beschreibung zwischen ---).")
    return data, "\n".join(lines[end + 1:]).strip()


def _is_text(path: Path) -> bool:
    try:
        head = path.read_bytes()[:4096]
    except OSError:
        return False
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
    except UnicodeDecodeError as exc:
        # A cut in the middle of a character at the end of the sample is fine.
        return exc.start >= len(head) - 3
    return True


def _split_list(value) -> list[str]:
    if not isinstance(value, str):
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def parse_perms(metadata) -> dict:
    """Rights from the front matter's metadata (string values, as the Agent Skills format asks)."""
    if not isinstance(metadata, dict):
        return {"hosts": [], "secrets": [], "scripts": False}
    hosts = list(dict.fromkeys(h.lower() for h in _split_list(metadata.get("orbit-hosts")) if HOST.match(h.lower())))
    secrets = []
    for entry in _split_list(metadata.get("orbit-secrets")):
        name, _, rest = entry.partition("@")
        host, _, header = rest.rpartition(":")
        host = host.lower()
        if SECRET_NAME.match(name) and host in hosts and HEADER.match(header) and all(s["name"] != name for s in secrets):
            secrets.append({"name": name, "host": host, "header": header})
    scripts = str(metadata.get("orbit-scripts", "")).strip().lower() in ("yes", "ja", "true")
    return {"hosts": hosts, "secrets": secrets, "scripts": scripts}


def merge_perms(base: dict, extra: dict) -> dict:
    hosts = list(dict.fromkeys([*base.get("hosts", []), *extra.get("hosts", [])]))
    secrets = list(base.get("secrets", []))
    secrets += [s for s in extra.get("secrets", []) if all(s["name"] != t["name"] for t in secrets)]
    return {"hosts": hosts, "secrets": secrets, "scripts": bool(base.get("scripts") or extra.get("scripts"))}


def grew(old: dict, new: dict) -> bool:
    """Does the new set allow anything the old one did not?"""
    old_secrets = {(s["name"], s["host"], s["header"]) for s in old.get("secrets", [])}
    return (bool(set(new.get("hosts", [])) - set(old.get("hosts", [])))
            or bool({(s["name"], s["host"], s["header"]) for s in new.get("secrets", [])} - old_secrets)
            or (bool(new.get("scripts")) and not old.get("scripts")))


def consent_lines(perms: dict) -> list[str]:
    lines = []
    if perms.get("hosts"):
        lines.append("Darf diese Websites abrufen: " + ", ".join(perms["hosts"]))
    if perms.get("secrets"):
        lines.append("Nutzt diese geheimen Schlüssel: " + ", ".join(f"{s['name']} (nur für {s['host']})" for s in perms["secrets"]))
    if perms.get("scripts"):
        lines.append("Darf Skripte auf diesem PC ausführen. ORBIT fragt jedes Mal vorher, am PC. "
                     "Ein bestätigtes Skript kann alles, was ein Programm auf dem PC kann.")
    return lines or ["Nur Anleitung und eigene Dateien, keine Websites, keine Skripte."]


def read_skill(folder: Path) -> dict:
    folder = Path(folder)
    md = folder / "SKILL.md"
    if not md.is_file():
        raise SkillError("Im Ordner fehlt die SKILL.md.")
    count, size = 0, 0
    files, scripts = [], []
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise SkillError("Der Skill enthält Verknüpfungen. Die übernimmt ORBIT nicht.")
        if not path.is_file():
            continue
        count += 1
        size += path.stat().st_size
        if count > MAX_FILES:
            raise SkillError(f"Der Skill hat zu viele Dateien (mehr als {MAX_FILES}).")
        if size > MAX_FOLDER:
            raise SkillError(f"Der Skill ist zu groß (mehr als {MAX_FOLDER // 1_000_000} MB).")
        rel = path.relative_to(folder).as_posix()
        top = rel.split("/", 1)[0]
        if top in READABLE and "/" in rel and _is_text(path):
            files.append(rel)
        elif top == "scripts" and rel.count("/") == 1 and path.suffix.lower() in SCRIPT_KINDS:
            scripts.append(rel)
    if md.stat().st_size > MAX_SKILL_MD:
        raise SkillError(f"Die SKILL.md ist zu groß (mehr als {MAX_SKILL_MD // 1000} KB).")
    try:
        text = md.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise SkillError("Die SKILL.md ist keine Textdatei in UTF-8.") from None
    data, body = _front_matter(text)
    name = data.get("name")
    if not isinstance(name, str) or not NAME.match(name):
        raise SkillError("Der Name fehlt oder passt nicht (nur kleine Buchstaben, Ziffern und Bindestriche).")
    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        raise SkillError("Die Beschreibung fehlt.")
    return {"name": name, "description": re.sub(r"\s+", " ", description).strip()[:1024], "instructions": body,
            "perms": parse_perms(data.get("metadata")), "files": files, "scripts": scripts, "size": size}


def safe_ref(folder: Path, rel: str) -> Optional[Path]:
    """A reference or asset text file of this skill, or None for anything else."""
    if not isinstance(rel, str) or "\\" in rel or "\x00" in rel:
        return None
    parts = PurePosixPath(rel).parts
    if len(parts) < 2 or parts[0] not in READABLE or any(p in ("..", ".", "") for p in parts) or PurePosixPath(rel).is_absolute():
        return None
    path = Path(folder).joinpath(*parts)
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_REF:
            return None
        if Path(folder).resolve() not in path.resolve().parents:
            return None
    except OSError:
        return None
    return path if _is_text(path) else None
