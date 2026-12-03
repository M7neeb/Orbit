"""Is anyone using the PC right now? Self-development only runs while nobody is.

Windows: time since the last keyboard/mouse input, and whether a fullscreen game, video or presentation
is running. Elsewhere both are unknown and ORBIT never starts on its own.
"""
from __future__ import annotations

import json
import os
import sys

USER_BACK_S = 60
# SHQueryUserNotificationState: 2 = busy (fullscreen app), 3 = Direct3D fullscreen, 4 = presentation mode.
BUSY_STATES = {2, 3, 4}


def _windows_idle_seconds() -> float:
    import ctypes

    class LastInputInfo(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_ulong)]

    info = LastInputInfo()
    info.cbSize = ctypes.sizeof(LastInputInfo)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        raise OSError("GetLastInputInfo failed")
    # Both are 32-bit millisecond counters that wrap after 49 days.
    now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
    return ((now - info.dwTime) & 0xFFFFFFFF) / 1000


def _windows_busy() -> bool:
    import ctypes

    state = ctypes.c_int(0)
    if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
        return False
    return state.value in BUSY_STATES


def idle_state() -> dict:
    # Tests describe the user through a small JSON file instead of a real keyboard.
    fake = os.environ.get("ORBIT_IDLE_FILE")
    if fake:
        try:
            with open(fake, encoding="utf-8") as fh:
                data = json.load(fh)
            return {"idle_s": data.get("idle_s"), "busy": bool(data.get("busy"))}
        except (OSError, ValueError):
            return {"idle_s": None, "busy": None}
    if sys.platform != "win32":
        return {"idle_s": None, "busy": None}
    try:
        return {"idle_s": _windows_idle_seconds(), "busy": _windows_busy()}
    except Exception:
        return {"idle_s": None, "busy": None}


def decide(*, idle_s: float | None, busy: bool | None, enabled: bool, idle_minutes: int, idle_run_active: bool,
           other_run_active: bool, ready: bool) -> str | None:
    """'start', 'stop' or None, for the scheduler's next step."""
    if idle_s is None:
        return None
    user_back = idle_s < USER_BACK_S or bool(busy)
    if idle_run_active:
        return "stop" if user_back or not enabled else None
    if not enabled or other_run_active or user_back or not ready:
        return None
    return "start" if idle_s >= idle_minutes * 60 else None
