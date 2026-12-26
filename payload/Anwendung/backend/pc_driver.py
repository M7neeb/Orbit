"""Carries out PC commands on Windows. ORBIT_PC_FAKE swaps in a stand-in that only writes down what it was asked."""
from __future__ import annotations

import base64
import collections
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path
from typing import Optional

WINDOWS = sys.platform == "win32"
NOT_HERE = "PC-Steuerung gibt es nur unter Windows."
APP_CACHE_SECONDS = 600
SKIP_DIRS = {"node_modules", "__pycache__", "appdata", "$recycle.bin", "system volume information"}
ONE_PIXEL_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")
NO_WINDOW = 0x08000000

VK = {"up": 0xAF, "down": 0xAE, "mute": 0xAD, "next": 0xB0, "prev": 0xB1, "playpause": 0xB3}
STEP_PRESSES = 5  # one press is 2 %, so "lauter" moves 10 %


def fold(text: str) -> str:
    """Lower case without accents, so "Ubung" finds "übung"."""
    plain = unicodedata.normalize("NFKD", text)
    return "".join(c for c in plain if not unicodedata.combining(c)).casefold()


def _name_matches(words: list[str], name: str) -> bool:
    folded = fold(name)
    return all(w in folded for w in words)


def search_files(query: str, folders: list, limit: int = 20, seconds: float = 5) -> list[str]:
    """Files and folders whose name holds every word of the query, shallow ones first."""
    words = fold(query).split()
    if not words:
        return []
    deadline = time.monotonic() + seconds
    queue = collections.deque(Path(f) for f in folders)
    hits: list[str] = []
    while queue and len(hits) < limit and time.monotonic() < deadline:
        try:
            with os.scandir(queue.popleft()) as found:
                entries = sorted(found, key=lambda e: e.name.casefold())
        except OSError:
            continue
        for entry in entries:
            if entry.name.startswith((".", "$", "~")) or _hidden(entry):
                continue
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_dir and entry.name.casefold() not in SKIP_DIRS:
                queue.append(Path(entry.path))
            if _name_matches(words, entry.name):
                hits.append(entry.path)
                if len(hits) >= limit:
                    break
    return hits


def _hidden(entry: os.DirEntry) -> bool:
    try:
        attributes = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return True
    return bool(attributes & 0x6)  # hidden or system


def winget_rows(text: str) -> list[dict]:
    """Name and id from winget's table. Columns are found from the header, whatever its language."""
    lines = [line.rsplit("\r", 1)[-1] for line in text.splitlines()]
    for i, line in enumerate(lines):
        columns = [m.start() for m in re.finditer(r"\S+", line)]
        if len(columns) >= 3 and line.startswith("Name") and i + 1 < len(lines) and lines[i + 1].startswith("---"):
            id_at, id_end = columns[1], columns[2]
            rows = []
            for row in lines[i + 2:]:
                name, package = row[:id_at].strip(), row[id_at:id_end].strip()
                if name and package:
                    rows.append({"name": name, "id": package})
            return rows
    return []


def run_ps(script: str, timeout: float = 60, **values) -> str:
    """Runs a PowerShell script. Values arrive as $env:ORBIT_<NAME> and never become part of the script."""
    env = dict(os.environ)
    for key, value in values.items():
        env["ORBIT_" + key.upper()] = str(value)
    prefix = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; $ErrorActionPreference = 'Stop'; "
    done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                           "-Command", prefix + script],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                          timeout=timeout, creationflags=NO_WINDOW)
    if done.returncode != 0:
        raise RuntimeError((done.stderr or done.stdout).strip()[:500] or "PowerShell ist fehlgeschlagen.")
    return done.stdout


def _run(args: list[str], timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=NO_WINDOW)


SCREENSHOT_PS = """
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -Name Dpi -Namespace Orbit -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();'
[Orbit.Dpi]::SetProcessDPIAware() | Out-Null
$area = [System.Windows.Forms.SystemInformation]::VirtualScreen
$picture = New-Object System.Drawing.Bitmap $area.Width, $area.Height
$canvas = [System.Drawing.Graphics]::FromImage($picture)
$canvas.CopyFromScreen($area.Left, $area.Top, 0, 0, $picture.Size)
$picture.Save($env:ORBIT_DEST, [System.Drawing.Imaging.ImageFormat]::Png)
$canvas.Dispose(); $picture.Dispose()
"""

CLOSE_PS = """
$name = $env:ORBIT_NAME
$count = 0
foreach ($p in Get-Process) {
  if ($p.MainWindowHandle -eq 0) { continue }
  if ($p.ProcessName -eq $name -or $p.MainWindowTitle.IndexOf($name, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
    if ($p.CloseMainWindow()) { $count++ }
  }
}
$count
"""

RECYCLE_PS = """
Add-Type -AssemblyName Microsoft.VisualBasic
$path = $env:ORBIT_PATH
if (Test-Path -LiteralPath $path -PathType Container) {
  [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($path, 'OnlyErrorDialogs', 'SendToRecycleBin')
} else {
  [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($path, 'OnlyErrorDialogs', 'SendToRecycleBin')
}
"""


COMMAND_END = "\n$orbitOk = $?; if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }; if (-not $orbitOk) { exit 1 }"

# Reads and uses another program's window the way a screen reader does, so it needs no picture and does not move the mouse.
# Without the last assembly, classic programs name every part "Pane" and give the text of a password field as its name.
# The first try fails inside Windows while it looks for its own list; the second one counts.
UI_PS = r"""
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, UIAutomationClientsideProviders
$parts = [UIAutomationClientsideProviders.UIAutomationClientSideProviders]::ClientSideProviderDescriptionTable
try { [System.Windows.Automation.ClientSettings]::RegisterClientSideProviders($parts) }
catch { [System.Windows.Automation.ClientSettings]::RegisterClientSideProviders($parts) }
"""

WINDOWS_PS = UI_PS + r"""
$A = [System.Windows.Automation.AutomationElement]
$out = @()
foreach ($w in $A::RootElement.FindAll('Children', [System.Windows.Automation.Condition]::TrueCondition)) {
  $c = $w.Current
  if (-not $c.Name -or $c.IsOffscreen -or $c.NativeWindowHandle -eq 0) { continue }
  $p = Get-Process -Id $c.ProcessId -ErrorAction SilentlyContinue
  $out += @{ handle = $c.NativeWindowHandle; title = $c.Name; program = "$($p.ProcessName)" }
}
ConvertTo-Json -Compress -InputObject @($out)
"""

LOOK_PS = UI_PS + r"""
$A = [System.Windows.Automation.AutomationElement]
$w = $A::FromHandle([IntPtr][long]$env:ORBIT_HANDLE)
$cache = New-Object System.Windows.Automation.CacheRequest
foreach ($p in $A::NameProperty, $A::ControlTypeProperty, $A::IsPasswordProperty, $A::IsEnabledProperty, $A::RuntimeIdProperty) { $cache.Add($p) }
$cache.Add([System.Windows.Automation.ValuePattern]::Pattern)
$cache.Add([System.Windows.Automation.ValuePattern]::ValueProperty)
$on = New-Object System.Windows.Automation.AndCondition (New-Object System.Windows.Automation.PropertyCondition $A::IsOffscreenProperty, $false), ([System.Windows.Automation.Automation]::ControlViewCondition)
$use = $cache.Activate()
try { $all = $w.FindAll('Descendants', $on) } finally { $use.Dispose() }
$out = @()
foreach ($e in $all) {
  if ($out.Count -ge 250) { break }
  $c = $e.Cached
  $kind = $c.ControlType.ProgrammaticName -replace 'ControlType\.', ''
  $value = $null
  $v = $null
  if (-not $c.IsPassword -and $e.TryGetCachedPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$v)) { $value = $v.Cached.Value }
  if (-not $c.Name -and $kind -notin 'Edit', 'Document', 'ComboBox') { continue }
  if ("$value".Length -gt 2000) { $value = $value.Substring(0, 2000) }
  $out += @{ id = ($e.GetRuntimeId() -join '.'); kind = $kind; name = "$($c.Name)"; value = "$value"; secret = $c.IsPassword; on = $c.IsEnabled }
}
ConvertTo-Json -Compress -InputObject @($out)
"""

ACT_PS = UI_PS + r"""
$A = [System.Windows.Automation.AutomationElement]
$gone = 'The window has changed. Look at it again.'
try { $w = $A::FromHandle([IntPtr][long]$env:ORBIT_HANDLE) } catch { throw $gone }
$e = $w.FindFirst('Descendants', (New-Object System.Windows.Automation.PropertyCondition $A::RuntimeIdProperty, ([int[]]($env:ORBIT_ID -split '\.'))))
if ($null -eq $e -or "$($e.Current.Name)" -ne "$env:ORBIT_LABEL") { throw $gone }
if (-not $e.Current.IsEnabled) { throw 'This is greyed out right now.' }
$p = $null
if ($env:ORBIT_DOES -eq 'write') {
  if ($e.Current.IsPassword) { throw 'ORBIT does not fill in passwords.' }
  if (-not $e.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$p) -or $p.Current.IsReadOnly) { throw 'Nothing can be written there.' }
  $p.SetValue("$env:ORBIT_TEXT")
} elseif ($e.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$p)) { $p.Invoke() }
elseif ($e.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$p)) { $p.Toggle() }
elseif ($e.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$p)) { $p.Select() }
elseif ($e.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern, [ref]$p)) { $p.Expand() }
else { throw 'This cannot be pressed.' }
"""


def ps_problem(exc: Exception) -> str:
    """The first line of what PowerShell complained about, without where in the script it was."""
    return next((line.strip() for line in str(exc).splitlines() if line.strip()), "It did not work.")


def move_target(path, to) -> Path:
    """Where a move ends up. Never replaces something that is already there."""
    source, target = Path(path), Path(to)
    if target.is_dir():
        target = target / source.name
    if target.exists():
        raise FileExistsError(f"„{target}“ gibt es schon.")
    return target


class WindowsDriver:
    def __init__(self):
        self._apps: list[dict] = []
        self._apps_at = 0.0
        self._lock = threading.Lock()

    def list_apps(self) -> list[dict]:
        with self._lock:
            if not self._apps or time.monotonic() - self._apps_at > APP_CACHE_SECONDS:
                found = json.loads(run_ps("Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress") or "[]")
                found = [found] if isinstance(found, dict) else found
                self._apps = [{"name": a["Name"], "id": a["AppID"]} for a in found if a.get("Name") and a.get("AppID")]
                self._apps_at = time.monotonic()
            return list(self._apps)

    def open_app(self, app_id: str) -> None:
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + app_id])

    def open_url(self, url: str) -> None:
        os.startfile(url)  # type: ignore[attr-defined]

    def open_path(self, path: str) -> None:
        os.startfile(path)  # type: ignore[attr-defined]

    def find_files(self, query: str, folders: list, limit: int = 20, seconds: float = 5) -> list[str]:
        return search_files(query, folders, limit, seconds)

    def _press(self, key: str, times: int = 1) -> None:
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        for _ in range(times):
            user32.keybd_event(VK[key], 0, 0, 0)
            user32.keybd_event(VK[key], 0, 2, 0)

    def volume(self, mode: str, value: Optional[int] = None) -> None:
        if mode == "set":
            self._press("down", 50)
            self._press("up", round((value or 0) / 2))
        elif mode == "unmute":
            # Any volume key ends mute; up then down leaves the level where it was.
            self._press("up")
            self._press("down")
        elif mode == "mute":
            self._press("mute")
        else:
            self._press(mode, STEP_PRESSES)

    def media(self, key: str) -> None:
        self._press(key)

    def screenshot(self, dest: Path) -> Path:
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        run_ps(SCREENSHOT_PS, dest=dest)
        return Path(dest)

    def power(self, mode: str, delay: int = 30) -> None:
        commands = {"shutdown": ["shutdown", "/s", "/t", str(delay)], "restart": ["shutdown", "/r", "/t", str(delay)],
                    "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], "signout": ["shutdown", "/l"]}
        done = _run(commands[mode])
        if done.returncode != 0 and mode != "sleep":
            raise RuntimeError((done.stderr or done.stdout).strip() or "Windows hat abgelehnt.")

    def cancel_power(self) -> bool:
        return _run(["shutdown", "/a"]).returncode == 0

    def close_app(self, name: str) -> int:
        out = run_ps(CLOSE_PS, name=name).strip().splitlines()
        return int(out[-1]) if out and out[-1].isdigit() else 0

    def recycle(self, path: str) -> None:
        run_ps(RECYCLE_PS, path=path)

    def move(self, path: str, to: str) -> str:
        return str(shutil.move(path, move_target(path, to)))

    def command(self, command: str, folder: str, seconds: float = 120) -> tuple[Optional[int], str]:
        """Runs a PowerShell command. The exit code is None when it had to be stopped."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("ORBIT_")}
        # A file and not a pipe: a program the command leaves running would keep a pipe open for ever.
        with tempfile.TemporaryFile() as out:
            run = subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                                    "[Console]::OutputEncoding = [Text.Encoding]::UTF8\n" + command + COMMAND_END],
                                   cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
            try:
                code: Optional[int] = run.wait(seconds)
            except subprocess.TimeoutExpired:
                code = None
                _run(["taskkill", "/PID", str(run.pid), "/T", "/F"])
            out.seek(0)
            return code, out.read(5_000_000).decode("utf-8", errors="replace").strip()

    def windows(self) -> list[dict]:
        return json.loads(run_ps(WINDOWS_PS, timeout=20) or "[]")

    def look(self, handle: int) -> list[dict]:
        return json.loads(run_ps(LOOK_PS, timeout=30, handle=handle) or "[]")

    def act(self, handle: int, element: str, label: str, does: str, text: str = "") -> None:
        try:
            run_ps(ACT_PS, timeout=20, handle=handle, id=element, label=label, does=does, text=text)
        except RuntimeError as exc:
            raise RuntimeError(ps_problem(exc)) from None

    def find_package(self, name: str) -> Optional[dict]:
        if name.startswith("-"):
            return None
        done = _run(["winget", "search", "--query", name, "--source", "winget", "--accept-source-agreements",
                     "--disable-interactivity"], timeout=120)
        rows = winget_rows(done.stdout)
        exact = [r for r in rows if fold(r["name"]) == fold(name)]
        return (exact or rows or [None])[0]

    def install(self, package_id: str) -> tuple[bool, str]:
        done = _run(["winget", "install", "--exact", "--id", package_id, "--source", "winget", "--silent",
                     "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity"],
                    timeout=1800)
        lines = [line.rsplit("\r", 1)[-1].strip() for line in (done.stdout + done.stderr).splitlines()]
        return done.returncode == 0, next((line for line in reversed(lines) if line), "")


class FakeDriver:
    """Stands in for Windows in tests: reads apps, files and packages from a JSON file and writes every call into it."""

    def __init__(self, state: Path):
        self.state = state
        self._lock = threading.Lock()

    def _call(self, method: str, *args):
        with self._lock:
            data = json.loads(self.state.read_text(encoding="utf-8"))
            data.setdefault("calls", []).append([method, list(args)])
            self.state.write_text(json.dumps(data), encoding="utf-8")
            return data

    def list_apps(self) -> list[dict]:
        return self._call("list_apps").get("apps", [])

    def open_app(self, app_id: str) -> None:
        self._call("open_app", app_id)

    def open_url(self, url: str) -> None:
        self._call("open_url", url)

    def open_path(self, path: str) -> None:
        self._call("open_path", path)

    def find_files(self, query: str, folders: list, limit: int = 20, seconds: float = 5) -> list[str]:
        words = fold(query).split()
        files = self._call("find_files", query).get("files", [])
        return [f for f in files if words and _name_matches(words, re.split(r"[\\/]", f)[-1])][:limit]

    def volume(self, mode: str, value: Optional[int] = None) -> None:
        self._call("volume", mode, *([] if value is None else [value]))

    def media(self, key: str) -> None:
        self._call("media", key)

    def screenshot(self, dest: Path) -> Path:
        self._call("screenshot", str(dest))
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).write_bytes(ONE_PIXEL_PNG)
        return Path(dest)

    def power(self, mode: str, delay: int = 30) -> None:
        self._call("power", mode, delay)

    def cancel_power(self) -> bool:
        self._call("cancel_power")
        return True

    def close_app(self, name: str) -> int:
        return int(self._call("close_app", name).get("closed", 1))

    def recycle(self, path: str) -> None:
        self._call("recycle", path)

    def move(self, path: str, to: str) -> str:
        self._call("move", path, to)
        return to

    def command(self, command: str, folder: str, seconds: float = 120) -> tuple[Optional[int], str]:
        code, text = self._call("command", command, folder).get("command", [0, "fine"])
        return code, text

    def windows(self) -> list[dict]:
        return self._call("windows").get("windows", [])

    def look(self, handle: int) -> list[dict]:
        return self._call("look", handle).get("elements", [])

    def act(self, handle: int, element: str, label: str, does: str, text: str = "") -> None:
        if "gone" in self._call("act", handle, element, label, does, text):
            raise RuntimeError("The window has changed. Look at it again.")

    def find_package(self, name: str) -> Optional[dict]:
        packages = self._call("find_package", name).get("packages", [])
        return next((p for p in packages if fold(name) in fold(p["name"]) or fold(name) in fold(p["id"])), None)

    def install(self, package_id: str) -> tuple[bool, str]:
        data = self._call("install", package_id)
        return (False, "Installation fehlgeschlagen.") if data.get("install_fails") else (True, "Erfolgreich installiert")


class NoDriver:
    def __getattr__(self, name):
        def refuse(*args, **kwargs):
            raise RuntimeError(NOT_HERE)
        return refuse


_windows: Optional[WindowsDriver] = None


def get_driver():
    global _windows
    fake = os.environ.get("ORBIT_PC_FAKE")
    if fake:
        return FakeDriver(Path(fake))
    if not WINDOWS:
        return NoDriver()
    if _windows is None:
        _windows = WindowsDriver()
    return _windows
