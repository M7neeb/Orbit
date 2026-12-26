"""What ORBIT may do on the PC: the fixed list of actions, and which ones ask first.

Only actions in ACTIONS ever run. A model answer is checked against the list before anything happens.
"""
from __future__ import annotations

import ntpath
import posixpath
import re
from pathlib import PurePath, PureWindowsPath
from typing import Callable, Mapping
from urllib.parse import urlsplit


def _text(value) -> bool:
    return isinstance(value, str) and 0 < len(value.strip()) <= 300 and not re.search(r"[\x00-\x1f\x7f]", value)


def _url(value) -> bool:
    if not isinstance(value, str) or len(value) > 2000 or re.search(r"\s", value):
        return False
    parts = urlsplit(value)
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def _one_of(*allowed: str) -> Callable:
    return lambda value: value in allowed


def _index(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 1000


def _percent(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 100


ACTIONS: dict[str, dict[str, Callable]] = {
    "open_app": {"name": _text},
    "open_site": {"url": _url},
    "find_files": {"query": _text},
    "open_found": {"index": _index},
    "volume": {"mode": _one_of("up", "down", "mute", "unmute", "set"), "value": _percent},
    "media": {"key": _one_of("playpause", "next", "prev")},
    "screenshot": {},
    "power": {"mode": _one_of("shutdown", "restart", "sleep", "signout")},
    "cancel_power": {},
    "close_app": {"name": _text},
    "delete_path": {"path": _text},
    "move_path": {"path": _text, "to": _text},
    "rename_path": {"path": _text, "to": _text},
    "install": {"name": _text},
}
ALWAYS_ASK = {"power", "close_app", "install"}
PATH_ACTIONS = {"delete_path", "move_path", "rename_path"}


def _norm(path: PurePath) -> PurePath:
    joiner = ntpath if isinstance(path, PureWindowsPath) else posixpath
    return type(path)(joiner.normpath(str(path)))


def _within(path: PurePath, base: PurePath) -> bool:
    windows = isinstance(path, PureWindowsPath)
    have = [p.lower() if windows else p for p in _norm(path).parts]
    want = [p.lower() if windows else p for p in _norm(base).parts]
    return have[:len(want)] == want


def orbit_area(root: PurePath, system_drive: str) -> PurePath:
    """Where ORBIT may change files without asking: its own drive, or only its folder when that is the system drive."""
    if isinstance(root, PureWindowsPath) and root.drive:
        if root.drive.lower() == system_drive.lower().rstrip("\\/"):
            return root
        return type(root)(root.drive + "\\")
    return root


def forbidden(path: PurePath, env: Mapping[str, str]) -> bool:
    path = _norm(path)
    if path.anchor and len(path.parts) <= 1:
        return True
    for key in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        if env.get(key) and _within(path, type(path)(env[key])):
            return True
    return False


def is_risky(action: dict, area: PurePath) -> bool:
    name = action["action"]
    if name in ALWAYS_ASK:
        return True
    if name not in PATH_ACTIONS:
        return False
    paths = [action["path"]] + ([action["to"]] if name == "move_path" else [])
    for raw in paths:
        path = type(area)(raw)
        if not path.is_absolute() or not _within(path, area):
            return True
    return False


def describe(action: dict) -> str:
    name = action["action"]
    if name == "power":
        return {"shutdown": "Shut the PC down in 30 seconds?", "restart": "Restart the PC in 30 seconds?",
                "sleep": "Send the PC to sleep?", "signout": "Sign out of Windows?"}[action["mode"]]
    if name == "close_app":
        return f"Close “{action['name']}”? Anything not saved is lost."
    if name == "delete_path":
        return f"Put “{action['path']}” in the recycle bin?"
    if name == "move_path":
        return f"Move “{action['path']}” to “{action['to']}”?"
    if name == "rename_path":
        return f"Rename “{action['path']}” to “{action['to']}”?"
    if name == "install":
        return f"Install “{action['name']}” with winget?"
    return "Do this?"


def split_path(path: str) -> tuple[str, str]:
    """Folder and name of a Windows or posix path, whichever system ORBIT runs on."""
    cut = max(path.rfind("\\"), path.rfind("/"))
    folder = path[:cut]
    if not folder or folder.endswith(":"):
        folder = path[:cut + 1]
    return folder, path[cut + 1:]
