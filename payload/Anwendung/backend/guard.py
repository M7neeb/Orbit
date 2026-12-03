"""Runs before every ORBIT server start (Start_ORBIT_Server.bat).

After ORBIT keeps a change to its own Python code it writes ORBIT_PENDING_CHECK.json and restarts. A
successful start deletes that file. If it is still there after MAX_STARTS starts, the change stopped
ORBIT from starting: the files from before the change are put back. Standard library only, so this
still works when the change broke something the server imports.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

MAX_STARTS = 2
NEW_FILE = "__ORBIT_NEW_FILE__"
APP_DIR = Path(__file__).resolve().parents[1]


def data_root() -> Path:
    return Path(os.environ.get("ORBIT_DATA_ROOT") or APP_DIR.parent)


def pending_path(root: Path) -> Path:
    return root / "Zwischenspeicher" / "ORBIT_PENDING_CHECK.json"


def rolled_back_path(root: Path) -> Path:
    return root / "Zwischenspeicher" / "ORBIT_ROLLED_BACK.json"


def restore(backup: Path, project_root: Path) -> list[str]:
    restored = []
    for saved in sorted(p for p in backup.rglob("*") if p.is_file()):
        rel = saved.relative_to(backup)
        target = project_root / rel
        if saved.read_bytes() == NEW_FILE.encode("utf-8"):
            target.unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(saved, target)
        restored.append(rel.as_posix())
    return restored


def check(root: Path | None = None, project_root: Path | None = None) -> str:
    root = root or data_root()
    project_root = project_root or APP_DIR.parent
    pending = pending_path(root)
    if not pending.exists():
        return "ok"
    try:
        info = json.loads(pending.read_text(encoding="utf-8"))
    except ValueError:
        pending.unlink()
        return "ok"
    info["starts"] = int(info.get("starts", 0)) + 1
    if info["starts"] <= MAX_STARTS:
        pending.write_text(json.dumps(info), encoding="utf-8")
        return "waiting"
    info["restored"] = restore(Path(info["backup"]), project_root)
    info["at"] = datetime.now(timezone.utc).isoformat()
    rolled_back_path(root).write_text(json.dumps(info), encoding="utf-8")
    pending.unlink()
    return "rolled_back"


if __name__ == "__main__":
    result = check()
    if result == "rolled_back":
        print("ORBIT startete nach seiner letzten Selbstaenderung nicht. Die vorherige Fassung wurde wiederhergestellt.")
    sys.exit(0)
