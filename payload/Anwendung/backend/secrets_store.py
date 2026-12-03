"""Secrets such as the Telegram bot token live in the Windows Credential Manager, never in a file ORBIT ships or backs up."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

SERVICE = "ORBIT"


def _file() -> Optional[Path]:
    # Tests run where no credential manager exists; they point this at a temporary file.
    path = os.environ.get("ORBIT_SECRETS_FILE")
    return Path(path) if path else None


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def get(name: str) -> Optional[str]:
    path = _file()
    if path:
        return _read(path).get(name)
    import keyring
    return keyring.get_password(SERVICE, name)


def set(name: str, value: str) -> None:  # noqa: A001
    path = _file()
    if path:
        data = _read(path)
        data[name] = value
        path.write_text(json.dumps(data), encoding="utf-8")
        return
    import keyring
    keyring.set_password(SERVICE, name, value)


def delete(name: str) -> None:
    path = _file()
    if path:
        data = _read(path)
        data.pop(name, None)
        path.write_text(json.dumps(data), encoding="utf-8")
        return
    import keyring
    from keyring.errors import PasswordDeleteError
    try:
        keyring.delete_password(SERVICE, name)
    except PasswordDeleteError:
        pass
