"""Starts and stops llama.cpp's server for ORBIT and finds the settings that run a model fastest on this PC."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import string
import struct
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional

import httpx

from . import engine, net

WINDOWS = sys.platform == "win32"
PROGRAM = "llama-server.exe" if WINDOWS else "llama-server"
# Comes with llama-server and works out the memory a model needs without loading it.
ESTIMATE = "llama-fit-params.exe" if WINDOWS else "llama-fit-params"
# llama.cpp's own installer brings one program for everything. Its "serve" hands the work to a shared service
# that ignores the model it is given; "serve-child" is the plain server.
ALL_IN_ONE = "llama.exe" if WINDOWS else "llama"
SHARD = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)
# What a model has read of ORBIT's instructions, about 300 MB each. Two, because a chat may have other tools than the next.
SHELF_KEEPS = 2
SHELF_ROOM = 5 * 1024 ** 3
# A 20 GB model comes from disk on the first start.
LOAD_TIMEOUT_S = 600
OLLAMA_MODEL_LAYER = "application/vnd.ollama.image.model"


@dataclass(frozen=True)
class Model:
    path: str
    name: str
    size: int


@dataclass(frozen=True)
class Setup:
    id: str
    options: tuple[str, ...] = ()


@dataclass
class Result:
    setup: str
    read_per_s: Optional[float] = None
    write_per_s: Optional[float] = None
    # Time for a typical question: 1,000 tokens to read, 200 to write.
    seconds: Optional[float] = None
    error: Optional[str] = None


def find_program(own_folder: Path, chosen: Optional[str] = None) -> Optional[Path]:
    """The path set by the user, ORBIT's own copy, then what is installed on the PC."""
    if chosen and Path(chosen).is_file():
        return Path(chosen)
    if own_folder.is_dir():
        own = next(iter(sorted(own_folder.rglob(PROGRAM), reverse=True)), None)
        if own:
            return own
    found = shutil.which(PROGRAM)
    if found:
        return Path(found)
    microsoft = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Microsoft"
    if WINDOWS:
        # A program installed while ORBIT runs is not on ORBIT's PATH yet. winget makes a link, or without
        # the right to do so leaves the program in its package folder.
        packages = sorted((microsoft / "WinGet" / "Packages").glob(f"ggml.llamacpp_*/**/{PROGRAM}"))
        for path in (microsoft / "WinGet" / "Links" / PROGRAM, *packages):
            if path.is_file():
                return path
    found = shutil.which(ALL_IN_ONE)
    if found:
        return Path(found)
    alone = microsoft / "WindowsApps" / ALL_IN_ONE
    return alone if WINDOWS and alone.is_file() else None


def command(program: Path) -> list[str]:
    return [str(program), "serve-child"] if program.name.lower() == ALL_IN_ONE else [str(program)]


def drives() -> list[Path]:
    """The disks built into this PC. A network drive could take minutes to search."""
    if not WINDOWS:
        return []
    import ctypes
    fixed = 3
    return [Path(d) for d in (f"{letter}:\\" for letter in string.ascii_uppercase) if ctypes.windll.kernel32.GetDriveTypeW(d) == fixed]


def usual_folders(home: Path) -> list[Path]:
    return [home / ".lmstudio" / "models", home / ".cache" / "lm-studio" / "models", home / ".cache" / "huggingface" / "hub",
            home / ".cache" / "llama.cpp", home / "AppData" / "Local" / "llama.cpp", home / "Models",
            *(drive / name for drive in drives() for name in ("Models", "AI/Models"))]


def find_models(folders: Iterable[Path], ollama_folder: Optional[Path] = None) -> list[Model]:
    found: dict[str, Model] = {}
    for folder in folders:
        if not folder.is_dir():
            continue
        for path in folder.rglob("*.gguf"):
            if path.name.lower().startswith("mmproj") or not path.is_file():
                continue
            shard = SHARD.search(path.name)
            if shard and int(shard[1]) != 1:
                continue
            files = [path]
            if shard:
                files = [path.with_name(f"{path.name[:shard.start()]}-{n:05d}-of-{shard[2]}.gguf") for n in range(1, int(shard[2]) + 1)]
                if not all(f.is_file() for f in files):
                    continue  # still downloading
            real = str(path.resolve())
            name = path.name[:shard.start()] if shard else path.stem
            found.setdefault(real, Model(str(path), name, sum(f.stat().st_size for f in files)))
    for model in _ollama_models(ollama_folder) if ollama_folder else []:
        found.setdefault(str(Path(model.path).resolve()), model)
    return sorted(found.values(), key=lambda m: m.name.lower())


def _ollama_models(folder: Path) -> list[Model]:
    """Ollama keeps plain model files under a hash; its manifests say which is which."""
    models = []
    manifests = folder / "manifests"
    for path in manifests.rglob("*") if manifests.is_dir() else []:
        if not path.is_file():
            continue
        try:
            layers = json.loads(path.read_text(encoding="utf-8")).get("layers") or []
            digest = next(layer["digest"] for layer in layers if layer.get("mediaType") == OLLAMA_MODEL_LAYER)
        except (OSError, ValueError, StopIteration, KeyError, AttributeError):
            continue
        blob = folder / "blobs" / digest.replace(":", "-")
        if blob.is_file():
            models.append(Model(str(blob), f"{path.parent.name}:{path.name} (Ollama)", blob.stat().st_size))
    return models


GGUF_NUMBERS = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
GGUF_TEXT, GGUF_LIST = 8, 9
_limits: dict[tuple, Optional[int]] = {}
_needs: dict[tuple, Optional[tuple[float, float]]] = {}


def _stamp(path: Path) -> tuple:
    found = path.stat()
    return str(path), found.st_size, found.st_mtime_ns


def context_limit(model: str) -> Optional[int]:
    """How many tokens the model was made for, from the head of its file. None when the file does not say."""
    try:
        key = _stamp(Path(model))
        if key not in _limits:
            _limits[key] = _read_limit(Path(model))
        return _limits[key]
    except OSError:
        return None


def _read_limit(path: Path) -> Optional[int]:
    with path.open("rb") as fh:
        def number(form: str):
            return struct.unpack("<" + form, fh.read(struct.calcsize("<" + form)))[0]

        def text() -> str:
            length = number("Q")
            if length > 10 ** 6:
                raise ValueError("no text")
            return fh.read(length).decode("utf-8", "replace")

        try:
            if fh.read(4) != b"GGUF" or number("I") < 2:
                return None
            number("Q")
            for _ in range(number("Q")):
                name, form = text(), number("I")
                if name.startswith("tokenizer."):
                    return None  # The word list is long, and the numbers of the model stand before it.
                if form == GGUF_TEXT:
                    text()
                elif form == GGUF_LIST:
                    inner, count = number("I"), number("Q")
                    if inner == GGUF_TEXT:
                        for _ in range(count):
                            text()
                    else:
                        fh.seek(count * struct.calcsize("<" + GGUF_NUMBERS[inner]), 1)
                else:
                    value = number(GGUF_NUMBERS[form])
                    if name.endswith(".context_length"):
                        return int(value) or None
        except (struct.error, ValueError, KeyError, OverflowError):
            pass
    return None


def memory_needs(program: Path, model: str) -> Optional[tuple[float, float]]:
    """GB for the model itself and GB for every token of context. None when this llama.cpp cannot tell."""
    tool = program.with_name(ESTIMATE)
    try:
        if not tool.is_file():
            return None
        key = (_stamp(tool), _stamp(Path(model)))
        if key not in _needs:
            low, high = 8192, 65536
            small, large = _estimate(tool, model, low), _estimate(tool, model, high)
            each = (large - small) / (high - low)
            _needs[key] = (small - each * low, each) if each >= 0 else None
        return _needs[key]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _estimate(tool: Path, model: str, context: int) -> float:
    done = subprocess.run([str(tool), "--model", model, "--ctx-size", str(context), "--parallel", "1", "--fit-print", "on"], capture_output=True, text=True,
                          errors="replace", timeout=60, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
    # One line for each device: its name, then MiB for the model, the context and the work.
    rows = re.findall(r"^\S+ (\d+) (\d+) (\d+)\s*$", done.stdout, re.M)
    if done.returncode or not rows:
        raise ValueError("no estimate")
    return sum(int(n) for row in rows for n in row) / 1024


def setups(threads: Optional[int]) -> list[Setup]:
    """What the speed test tries. llama.cpp fits each of them to the free graphics memory by itself."""
    cores = max(1, (threads or 2) // 2)
    most = str(max(1, cores - 1))
    return [
        Setup("balanced", ("--threads", most)),
        Setup("big-batches", ("--threads", most, "--batch-size", "2048", "--ubatch-size", "2048")),
        Setup("all-cores", ("--threads", str(cores))),
        Setup("expert-cache", ("--moe-cache-fit",)),
    ]


def eyes(model: str) -> Optional[Path]:
    """The file that lets a model see pictures. It lies next to the model and is called mmproj."""
    place = Path(model).parent
    if not model or not place.is_dir():
        return None
    # A folder with several models can hold one for each, named after it.
    found, name = sorted(place.glob("*mmproj*.gguf")), SHARD.sub("", Path(model).stem + ".gguf").lower()
    return next((p for p in found if name[:12] in p.name.lower()), found[0] if found else None)


def arguments(model: str, port: int, context: int, setup: Setup, shelf: Path) -> list[str]:
    return ["--model", model, "--host", "127.0.0.1", "--port", str(port), "--ctx-size", str(context), "--parallel", "1",
            # Looking at a picture is short work, and the graphics memory is full with the model.
            *(("--mmproj", str(see), "--no-mmproj-offload") if (see := eyes(model)) else ()),
            "--no-webui", "--jinja", "--slot-save-path", str(shelf), *setup.options]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _end_with_orbit(process: subprocess.Popen):
    """Windows only: the server ends when ORBIT does, even after a crash. The returned handle must be kept."""
    if not WINDOWS:
        return None
    import ctypes
    from ctypes import wintypes

    class Limits(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [("Basic", Limits), ("Io", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    limits = ExtendedLimits()
    limits.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
    kernel.AssignProcessToJobObject(job, int(process._handle))
    return job


def _close_job(job) -> None:
    """Ends everything still running in the job, also what the server itself started."""
    if job:
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32")
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle(job)


@dataclass
class Server:
    """One running llama-server. ORBIT never has two of them."""
    program: Path
    log_path: Path
    context: int = 8192
    process: Optional[subprocess.Popen] = None
    model: Optional[str] = None
    setup: Optional[Setup] = None
    port: int = 0
    # What the model really got: llama.cpp lowers the context for a model that cannot use more.
    loaded_context: int = 0
    asked_context: int = 0
    key: str = ""
    # Started, and nobody has asked anything yet.
    fresh: bool = False
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _job: object = None

    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def connection(self) -> engine.Connection:
        return engine.Connection("openai", f"http://127.0.0.1:{self.port}", self.key)

    @property
    def shelf(self) -> Path:
        return self.log_path.parents[1] / "Zwischenspeicher" / "llama"

    def shelf_name(self, start: str) -> str:
        """Another model, program, setup or text needs a file of its own: the state of one is noise to the other."""
        parts = [_stamp(self.program), _stamp(Path(self.model or "")), self.loaded_context, self.setup and self.setup.options, start]
        return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:24] + ".bin"

    async def _slot(self, action: str, name: str) -> bool:
        try:
            async with httpx.AsyncClient(timeout=60.0, trust_env=False, verify=net.tls()) as client:
                answer = await client.post(f"http://127.0.0.1:{self.port}/slots/0?action={action}", json={"filename": name},
                                           headers={"Authorization": f"Bearer {self.key}"})
            return answer.status_code == 200
        except httpx.HTTPError:
            return False

    async def recall(self, start: str) -> bool:
        """Puts back what an earlier run has read of `start`. Reading it again takes a big model half a minute."""
        if not (self.fresh and self.alive()):
            return False
        self.fresh = False
        try:
            path = self.shelf / self.shelf_name(start)
            if not path.is_file():
                return False
            if await self._slot("restore", path.name):
                os.utime(path)
                return True
            path.unlink(missing_ok=True)
        except OSError:
            pass
        return False

    async def remember(self, start: str) -> None:
        """Keeps what was just read. Only right after `start` itself: a question must never land in the file."""
        try:
            path = self.shelf / self.shelf_name(start)
            if path.is_file() or shutil.disk_usage(self.shelf).free < SHELF_ROOM:
                return
            half = path.with_suffix(".half")
            if await self._slot("save", half.name) and half.is_file():
                half.replace(path)
            half.unlink(missing_ok=True)
            for old in sorted(self.shelf.glob("*.bin"), key=lambda p: p.stat().st_mtime, reverse=True)[SHELF_KEEPS:]:
                old.unlink(missing_ok=True)
        except OSError:
            pass  # It is only slower without.

    def last_error(self) -> str:
        try:
            lines = self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-80:]
        except OSError:
            return ""
        # Its log lines look like "0.00.149.241 E llama_model_load: error loading model: ...".
        bad = [m[1] for line in lines if (m := re.match(r"^[\d.]+ E (.+)", line))] or [line for line in lines if "error" in line.lower()]
        return (bad[0] if bad else lines[-1] if lines else "").strip()[:300]

    async def start(self, model: str, setup: Setup) -> None:
        """Returns once the model is loaded. Does nothing when exactly this is already running."""
        async with self.lock:
            if self.alive() and (self.model, self.setup, self.asked_context, self.eyes) == (model, setup, self.context, eyes(model)) and await self._listens():
                return
            await self._stop()
            if not Path(model).is_file():
                raise engine.EngineError(f"The model file is gone: {model}", "refused")
            self.port, self.key = _free_port(), secrets.token_urlsafe(24)
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self.shelf.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("wb") as out:
                try:
                    self.process = subprocess.Popen(
                        [*command(self.program), *arguments(model, self.port, self.context, setup, self.shelf)], stdout=out, stderr=subprocess.STDOUT,
                        stdin=subprocess.DEVNULL, env={**os.environ, "LLAMA_API_KEY": self.key},
                        creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
                except OSError as exc:
                    raise engine.EngineError(f"llama.cpp could not be started: {exc}", "refused") from exc
            self._job = _end_with_orbit(self.process)
            self.model, self.setup, self.asked_context, self.eyes = model, setup, self.context, eyes(model)
            try:
                await self._wait_until_loaded()
                self.fresh = True
            except BaseException:
                await self._stop()
                raise

    async def _listens(self) -> bool:
        """After a crash Windows lists the program a moment longer, although nobody answers there any more."""
        try:
            async with httpx.AsyncClient(timeout=5.0, trust_env=False, verify=net.tls()) as client:
                await client.get(f"http://127.0.0.1:{self.port}/health")
        except httpx.ConnectError:
            return False
        except httpx.HTTPError:
            pass  # busy, but there
        return True

    async def _wait_until_loaded(self) -> None:
        end = time.monotonic() + LOAD_TIMEOUT_S
        async with httpx.AsyncClient(timeout=5.0, trust_env=False, verify=net.tls()) as client:
            while time.monotonic() < end:
                if not self.alive():
                    error = self.last_error()
                    if re.search(r"alloc|out of (device )?memory", error, re.I):
                        raise engine.EngineError(f"There is not enough memory for this model with {self.context:,} tokens of context. Choose a smaller context size under Settings, Model.", "refused")
                    raise engine.EngineError(error or "llama.cpp stopped while loading the model.", "refused")
                try:
                    if (await client.get(f"http://127.0.0.1:{self.port}/health")).status_code == 200:
                        self.loaded_context = await self._real_context(client)
                        return
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.25)
        raise engine.EngineError("Loading the model took longer than ten minutes.", "timeout")

    async def _real_context(self, client: httpx.AsyncClient) -> int:
        try:
            props = (await client.get(f"http://127.0.0.1:{self.port}/props", headers={"Authorization": f"Bearer {self.key}"})).json()
            return int(props["default_generation_settings"]["n_ctx"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return self.context

    async def stop(self) -> None:
        async with self.lock:
            await self._stop()

    async def _stop(self) -> None:
        process, self.process, self.model, self.setup = self.process, None, None, None
        job, self._job = self._job, None
        if process is not None:
            await asyncio.to_thread(_end, process, job)

    def stop_now(self) -> None:
        """For the moment ORBIT itself closes."""
        process, self.process = self.process, None
        job, self._job = self._job, None
        if process is not None:
            _end(process, job)


def _end(process: subprocess.Popen, job=None) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(10)
    _close_job(job)


def _question(round_: int) -> str:
    # The two rounds start differently, so the second cannot reuse what the first one read.
    lines = [f"{round_ * 1000 + n}. The library on street {n * 7 % 90} opens at {n % 12 + 1} and lends {n * 3} books a week." for n in range(28)]
    return "\n".join(lines) + "\n\nDescribe in several full sentences what this list is about."


async def measure(result: Result, connection: engine.Connection, model: str, context: int) -> None:
    # The first round warms up: it still pulls parts of the model from disk. The second one counts.
    for round_, tokens in ((1, 16), (2, 64)):
        async for event in engine.stream(connection, [{"role": "user", "content": _question(round_)}], model=model,
                                         context=context, max_tokens=tokens, temperature=0.2):
            if event["type"] == "done":
                result.read_per_s, result.write_per_s = event["stats"]["read_per_s"], event["stats"]["write_per_s"]
    if result.read_per_s and result.write_per_s:
        result.seconds = round(1000 / result.read_per_s + 200 / result.write_per_s, 1)
    else:
        result.error = "The model answered without a measurable speed."


async def speed_test(server: Server, model: str, candidates: list[Setup], on_step: Callable[[Result], None]) -> list[Result]:
    """Tries every setup and returns the results, fastest first. One that does not load is reported and skipped."""
    results = []
    for setup in candidates:
        result = Result(setup.id)
        try:
            await server.start(model, setup)
            await measure(result, server.connection(), "local", server.loaded_context)
        except engine.EngineError as exc:
            result.error = str(exc)
        results.append(result)
        on_step(result)
    await server.stop()
    return sorted(results, key=lambda r: (r.seconds is None, r.seconds or 0))
