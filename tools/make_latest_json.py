"""Write latest.json, the file the desktop app reads to find a new version.

Usage: python tools/make_latest_json.py <setup.exe> <out.json>
The notes are the "NEU IN <version>" section of payload/README_ORBIT.txt, so the dashboard shows the
same text as the readme.
"""
from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DOWNLOAD = "https://github.com/M7neeb/Orbit/releases/download"


def notes(readme: str, version: str) -> str:
    match = re.search(rf"^NEU IN {re.escape(version)}\b.*?$\n(.*?)(?:\n\s*\n|\Z)", readme, re.M | re.S)
    if not match:
        raise SystemExit(f"README_ORBIT.txt has no section 'NEU IN {version}'")
    return match.group(1).strip()


def latest(version: str, setup_name: str, signature: str, readme: str) -> dict:
    return {
        "version": version,
        "notes": notes(readme, version),
        "pub_date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platforms": {"windows-x86_64": {"signature": signature.strip(), "url": f"{DOWNLOAD}/v{version}/{setup_name}"}},
    }


def main() -> None:
    setup, out = Path(sys.argv[1]), Path(sys.argv[2])
    version = (REPO / "VERSION").read_text(encoding="utf-8").strip()
    signature = Path(str(setup) + ".sig").read_text(encoding="utf-8")
    readme = (REPO / "payload" / "README_ORBIT.txt").read_text(encoding="utf-8-sig")
    out.write_text(json.dumps(latest(version, setup.name, signature, readme), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{out}: {version}")


if __name__ == "__main__":
    main()
