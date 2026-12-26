"""Write update.json, the file the desktop app reads to find a new version.

Usage: python tools/make_update_json.py <setup.exe> <out.json>
The notes are the section of this version in CHANGES.md. Versions before 1.0 look for latest.json and
find none, so they stay as they are until somebody runs the new setup.
"""
from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DOWNLOAD = "https://github.com/M7neeb/Orbit/releases/download"


def notes(changes: str, version: str) -> str:
    match = re.search(rf"^## {re.escape(version)}\s*$\n+(.*?)(?=^## |\Z)", changes, re.M | re.S)
    if not match:
        raise SystemExit(f"CHANGES.md has no section '{version}'")
    return match.group(1).strip()


def latest(version: str, setup_name: str, signature: str, changes: str) -> dict:
    return {
        "version": version,
        "notes": notes(changes, version),
        "pub_date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platforms": {"windows-x86_64": {"signature": signature.strip(), "url": f"{DOWNLOAD}/v{version}/{setup_name}"}},
    }


def main() -> None:
    setup, out = Path(sys.argv[1]), Path(sys.argv[2])
    version = (REPO / "VERSION").read_text(encoding="utf-8").strip()
    signature = Path(str(setup) + ".sig").read_text(encoding="utf-8")
    changes = (REPO / "CHANGES.md").read_text(encoding="utf-8")
    out.write_text(json.dumps(latest(version, setup.name, signature, changes), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{out}: {version}")


if __name__ == "__main__":
    main()
