"""Detects processor, memory and graphics card so ORBIT can fit its settings to the PC.

Standard library only: registry and kernel32 on Windows, /proc elsewhere. Any lookup may fail;
the value is then simply missing.
"""
from __future__ import annotations

import os
import platform
import sys

GB = 1024 ** 3
GPU_CLASS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"


def _windows_ram() -> float | None:
    import ctypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(MemoryStatus)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return status.ullTotalPhys / GB
    return None


def _windows_cpu() -> str | None:
    import winreg

    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
        return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()


def _windows_gpus() -> list[dict]:
    # Win32_VideoController caps at 4 GB; the 64-bit value only exists in the registry.
    import winreg

    gpus = []
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, GPU_CLASS) as cls:
        index = 0
        while True:
            try:
                sub = winreg.EnumKey(cls, index)
            except OSError:
                break
            index += 1
            if not sub.isdigit():
                continue
            try:
                with winreg.OpenKey(cls, sub) as key:
                    name = str(winreg.QueryValueEx(key, "DriverDesc")[0])
                    try:
                        vram = int(winreg.QueryValueEx(key, "HardwareInformation.qwMemorySize")[0])
                    except OSError:
                        raw = winreg.QueryValueEx(key, "HardwareInformation.MemorySize")[0]
                        vram = int.from_bytes(raw, "little") if isinstance(raw, bytes) else int(raw)
                    gpus.append({"name": name, "vram_gb": round(vram / GB, 1)})
            except OSError:
                continue
    return gpus


def _linux_ram() -> float | None:
    with open("/proc/meminfo", encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) * 1024 / GB
    return None


def _linux_cpu() -> str | None:
    with open("/proc/cpuinfo", encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return None


def _try(func, default=None):
    try:
        return func()
    except Exception:
        return default


def detect() -> dict:
    windows = sys.platform == "win32"
    ram = _try(_windows_ram if windows else _linux_ram)
    gpus = _try(_windows_gpus, []) if windows else []
    return {
        "os": f"{platform.system()} {platform.release()}",
        "cpu": _try(_windows_cpu if windows else _linux_cpu) or platform.processor() or None,
        "cpu_threads": os.cpu_count(),
        "ram_gb": round(ram, 1) if ram else None,
        "gpus": gpus,
    }


def best_vram(info: dict) -> float | None:
    values = [g["vram_gb"] for g in info.get("gpus", []) if g.get("vram_gb")]
    return max(values) if values else None


def recommended_context(info: dict) -> int:
    """A context window that fits into graphics memory next to a ~12B model."""
    vram = best_vram(info)
    if vram is None:
        return 8192
    if vram >= 20:
        return 32768
    if vram >= 12:
        return 16384
    if vram >= 8:
        return 8192
    return 4096


def model_fits(size_bytes: int | None, info: dict) -> bool | None:
    vram = best_vram(info)
    if not size_bytes or vram is None:
        return None
    # Leave some room for the context.
    return size_bytes / GB <= vram * 0.85
