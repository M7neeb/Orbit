"""Builds the install package ORBIT_<version>.zip from the repository.

Usage: python tools/build_release.py [output folder]   (default: dist/)
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# These files are not part of the package users download.
# Top level only: payload/Anwendung/tests ships, the update script runs it.
TOP_SKIP = {"tests", "tools", "dist", "desktop"}
SKIP_DIRS = {"__pycache__"}
SKIP_FILES = {".gitignore", ".gitattributes", "README.md", "VERSION", "ruff.toml", "requirements-dev.txt"}
WINDOWS_TEXT = {".bat", ".cmd", ".ps1", ".txt"}


def version() -> str:
    return (REPO / "VERSION").read_text(encoding="utf-8").strip()


def package_files() -> list[Path]:
    files = []
    for path in sorted(REPO.rglob("*")):
        rel = path.relative_to(REPO)
        # Hidden folders (.git, tool caches) never go into the package.
        if path.is_dir() or rel.parts[0] in TOP_SKIP or any(p in SKIP_DIRS or p.startswith(".") for p in rel.parts[:-1]):
            continue
        if len(rel.parts) == 1 and rel.name in SKIP_FILES:
            continue
        if path.suffix == ".pyc":
            continue
        files.append(rel)
    return files


def windows_bytes(path: Path) -> bytes:
    data = path.read_bytes()
    if path.suffix.lower() in WINDOWS_TEXT:
        # Always ship CRLF whatever the checkout has; cmd.exe misbehaves with labels otherwise.
        data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return data


def build(out_dir: Path) -> Path:
    v = version()
    top = f"ORBIT_Selbstentwicklungs_Installer_{v}"
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"ORBIT_{v}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in package_files():
            zf.writestr(f"{top}/{rel.as_posix()}", windows_bytes(REPO / rel))
    return target


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "dist"
    print(build(out))
