"""Finding models and running llama-server. A small Python program stands in for the real one."""
from __future__ import annotations

import asyncio
import json
import os
import stat
import sys
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import engine, llama_server as ls  # noqa: E402

FAKE = '''
import json, os, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
args = sys.argv[1:]
option = lambda name: args[args.index(name) + 1]
if "broken" in option("--model"):
    print("0.00.149.241 E llama_model_load: error loading model: unknown model architecture: 'x'", flush=True)
    print("0.00.150.000 I srv: cleaning up before exit", flush=True)
    sys.exit(1)
if "--moe-cache-fit" in args:
    print("error: invalid argument: --moe-cache-fit", flush=True)
    sys.exit(1)
speed = 40.0 if "2048" in args else 10.0
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"default_generation_settings": {"n_ctx": 4096}}' if self.path == "/props" else b"{}")
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        ok = self.headers.get("Authorization") == "Bearer " + os.environ["LLAMA_API_KEY"]
        self.send_response(200 if ok else 401); self.end_headers()
        if not ok:
            return
        t = {"cache_n": 0, "prompt_n": 700, "prompt_per_second": 200.0, "predicted_n": 64, "predicted_per_second": speed}
        for c in ({"choices": [{"delta": {"content": "x"}}], "timings": t}, {"choices": [{"delta": {}, "finish_reason": "stop"}]}):
            self.wfile.write(("data: " + json.dumps(c) + "\\n\\n").encode())
        self.wfile.write(b"data: [DONE]\\n\\n")
    def log_message(self, *a): pass
HTTPServer(("127.0.0.1", int(option("--port"))), H).serve_forever()
'''


def write(path: Path, size: int = 10) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Windows lets go of the log a moment later
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)


def gguf(path: Path, *entries: bytes) -> Path:
    path.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, len(entries)) + b"".join(entries) + b"weights")
    return path


def entry(name: str, form: int, value: bytes) -> bytes:
    return struct.pack("<Q", len(name)) + name.encode() + struct.pack("<I", form) + value


def text(value: str) -> bytes:
    return struct.pack("<Q", len(value)) + value.encode()


class LimitTest(Folder):
    def test_the_file_says_how_much_the_model_can_use(self):
        before = (entry("general.architecture", 8, text("qwen4exp")), entry("general.tags", 9, struct.pack("<IQ", 8, 2) + text("a") + text("bc")),
                  entry("x.sections", 9, struct.pack("<IQ", 5, 3) + bytes(12)), entry("x.scale", 12, struct.pack("<d", 1.5)))
        found = gguf(self.dir / "m.gguf", *before, entry("qwen4exp.context_length", 4, struct.pack("<I", 1048576)))
        self.assertEqual(ls.context_limit(str(found)), 1048576)
        gguf(found, *before, *before, entry("qwen4exp.context_length", 10, struct.pack("<Q", 40960)))
        self.assertEqual(ls.context_limit(str(found)), 40960, "another file under the same name")

    def test_a_file_that_does_not_say(self):
        name = self.dir / "m.gguf"
        self.assertIsNone(ls.context_limit(str(name)))
        for broken in (b"", b"x" * 1000, b"GGUF", b"GGUF" + struct.pack("<IQQ", 3, 0, 5), b"GGUF" + struct.pack("<IQQQ", 3, 0, 5, 2 ** 60)):
            name.write_bytes(broken)
            self.assertIsNone(ls.context_limit(str(name)), broken[:30])
        gguf(name, entry("tokenizer.ggml.tokens", 9, struct.pack("<IQ", 8, 1) + text("a")), entry("x.context_length", 4, struct.pack("<I", 5)))
        self.assertIsNone(ls.context_limit(str(name)))

    def test_the_memory_of_every_size(self):
        model, tool = write(self.dir / "m.gguf"), write(self.dir / ls.ESTIMATE)
        with mock.patch.object(ls, "_estimate", lambda tool, model, context: 30 + context / 40000) as _:
            base, each = ls.memory_needs(self.dir / ls.PROGRAM, str(model))
        self.assertAlmostEqual(base, 30)
        self.assertAlmostEqual(base + each * 1048576, 56.2144)
        tool.unlink()
        self.assertIsNone(ls.memory_needs(self.dir / ls.PROGRAM, str(model)), "an older llama.cpp has no such tool")

    def test_the_answer_of_the_tool(self):
        def run(out, code=0):
            return mock.patch.object(ls.subprocess, "run", lambda *a, **k: ls.subprocess.CompletedProcess(a, code, out, ""))
        with run("0.00.1 I printing estimated memory in MiB\nVulkan0 18655 1663 540 \nHost 11320 0 37 \n"):
            self.assertAlmostEqual(ls._estimate(Path("t"), "m", 65536), 32215 / 1024)
        for bad in (run("nothing"), run("Host 1 2 3", 1)):
            with bad, self.assertRaises(ValueError):
                ls._estimate(Path("t"), "m", 65536)


class FindTest(Folder):
    def test_split_files_count_once_with_their_full_size(self):
        for n in (1, 2, 3):
            write(self.dir / "a" / f"Qwen4-35B-UD-IQ4_XS-0000{n}-of-00003.gguf", 100)
        write(self.dir / "small.gguf", 7)
        write(self.dir / "mmproj-F16.gguf")
        write(self.dir / "half-00001-of-00002.gguf")
        self.assertEqual([(m.name, m.size) for m in ls.find_models([self.dir, self.dir, self.dir / "missing"])],
                         [("Qwen4-35B-UD-IQ4_XS", 300), ("small", 7)])

    def test_ollama_models_are_found_by_name(self):
        write(self.dir / "blobs" / "sha256-abc", 50)
        manifest = self.dir / "manifests" / "registry.ollama.ai" / "library" / "qwen4" / "35b"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"layers": [{"mediaType": "application/vnd.ollama.image.template", "digest": "sha256:zzz"},
                                                   {"mediaType": ls.OLLAMA_MODEL_LAYER, "digest": "sha256:abc"}]}))
        manifest.with_name("broken").write_text("not json")
        self.assertEqual([(m.name, m.size) for m in ls.find_models([], self.dir)], [("qwen4:35b (Ollama)", 50)])

    def test_program_order(self):
        chosen, own = write(self.dir / "mine" / "server"), write(self.dir / "own" / "b1" / ls.PROGRAM)
        self.assertEqual(ls.find_program(self.dir / "own", str(chosen)), chosen)
        self.assertEqual(ls.find_program(self.dir / "own", str(self.dir / "gone")), own)

    def look(self, *on_path: Path) -> Path | None:
        """Searches a PC where only these programs are on the PATH ORBIT was started with."""
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.dir)}), mock.patch.object(ls, "WINDOWS", True), \
                mock.patch.object(ls.shutil, "which", lambda name: next((str(p) for p in on_path if p.name == name), None)):
            return ls.find_program(self.dir / "own")

    def test_winget_without_a_link(self):
        self.assertIsNone(self.look())
        packed = write(self.dir / "Microsoft/WinGet/Packages/ggml.llamacpp_Microsoft.Winget.Source_8wekyb3d8bbwe" / ls.PROGRAM)
        self.assertEqual(self.look(), packed)
        self.assertEqual(self.look(self.dir / "bin" / ls.ALL_IN_ONE), packed, "the plain server comes first")
        link = write(self.dir / "Microsoft/WinGet/Links" / ls.PROGRAM)
        self.assertEqual(self.look(), link)

    def test_llama_cpp_from_its_own_installer(self):
        alone = write(self.dir / "Microsoft/WindowsApps" / ls.ALL_IN_ONE)
        self.assertEqual(self.look(), alone)
        self.assertEqual(self.look(self.dir / "bin" / ls.ALL_IN_ONE), self.dir / "bin" / ls.ALL_IN_ONE)
        self.assertEqual(ls.command(alone), [str(alone), "serve-child"])
        self.assertEqual(ls.command(self.dir / ls.PROGRAM), [str(self.dir / ls.PROGRAM)])

    def test_model_folders_on_every_disk(self):
        write(self.dir / "AI" / "Models" / "Qwen4-35B" / "Qwen4-35B.gguf")
        with mock.patch.object(ls, "drives", lambda: [self.dir]):
            self.assertEqual([m.name for m in ls.find_models(ls.usual_folders(self.dir / "home"))], ["Qwen4-35B"])

    def test_only_this_pc_can_reach_it(self):
        args = ls.arguments("m.gguf", 5000, 16384, ls.Setup("x", ("--threads", "5")), self.dir)
        self.assertEqual(args[args.index("--host") + 1], "127.0.0.1")
        self.assertIn("--no-webui", args)
        self.assertNotIn("--api-key", args)

    def test_setups_leave_a_core_free(self):
        options = {s.id: s.options for s in ls.setups(12)}
        self.assertEqual(options["balanced"], ("--threads", "5"))
        self.assertEqual(options["all-cores"], ("--threads", "6"))
        self.assertEqual({s.id: s.options for s in ls.setups(None)}["balanced"], ("--threads", "1"))


class RunTest(Folder):
    def setUp(self):
        super().setUp()
        script = self.dir / "fake.py"
        script.write_text(FAKE)
        if ls.WINDOWS:
            self.program = self.dir / "llama-server.cmd"
            self.program.write_text(f'@"{sys.executable}" "{script}" %*\n')
        else:
            self.program = self.dir / "llama-server"
            self.program.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
            self.program.chmod(self.program.stat().st_mode | stat.S_IEXEC)
        self.server = ls.Server(self.program, self.dir / "logs" / "llama.log")
        self.addCleanup(self.server.stop_now)

    def test_start_answer_stop(self):
        async def go():
            model = str(write(self.dir / "good.gguf"))
            await self.server.start(model, ls.Setup("a"))
            first = self.server.process
            self.assertEqual((self.server.context, self.server.loaded_context), (8192, 4096))
            await self.server.start(model, ls.Setup("a"))
            self.assertIs(self.server.process, first)
            events = [e async for e in engine.stream(self.server.connection(), [], model="x", context=1, max_tokens=1, temperature=0)]
            self.assertEqual(events[-1]["type"], "done")
            await self.server.start(model, ls.Setup("b", ("--threads", "2")))
            self.assertIsNotNone(first.poll())
            second = self.server.process
            await self.server.stop()
            self.assertIsNotNone(second.poll())
            self.assertFalse(self.server.alive())
        asyncio.run(go())

    def test_a_program_that_nobody_can_reach_is_replaced(self):
        async def go():
            model = str(write(self.dir / "good.gguf"))
            await self.server.start(model, ls.Setup("a"))
            first = self.server.process
            self.server.port = ls._free_port()  # just crashed: still listed as running, but nobody listens
            await self.server.start(model, ls.Setup("a"))
            self.assertIsNot(self.server.process, first)
            self.assertTrue(await self.server._listens())
        asyncio.run(go())

    @unittest.skipUnless(ls.WINDOWS, "Windows only")
    def test_it_ends_when_orbit_is_gone(self):
        async def go():
            await self.server.start(str(write(self.dir / "good.gguf")), ls.Setup("a"))
            # Windows closes this handle by itself when ORBIT crashes.
            job, self.server._job = self.server._job, None
            self.assertTrue(job)
            ls._close_job(job)
            self.server.process.wait(10)
            self.assertFalse(self.server.alive())
        asyncio.run(go())

    def test_a_model_that_does_not_load_says_why(self):
        async def go():
            with self.assertRaises(engine.EngineError) as caught:
                await self.server.start(str(write(self.dir / "broken.gguf")), ls.Setup("a"))
            self.assertIn("unknown model architecture", str(caught.exception))
            self.assertFalse(self.server.alive())
            with self.assertRaises(engine.EngineError):
                await self.server.start(str(self.dir / "gone.gguf"), ls.Setup("a"))
        asyncio.run(go())

    def test_speed_test_puts_the_fastest_first_and_skips_what_fails(self):
        steps = []
        results = asyncio.run(ls.speed_test(self.server, str(write(self.dir / "good.gguf")), ls.setups(12), steps.append))
        self.assertEqual(len(steps), 4)
        self.assertEqual((results[0].setup, results[0].write_per_s, results[0].seconds), ("big-batches", 40.0, 10.0))
        self.assertEqual(results[-1].setup, "expert-cache")
        self.assertIn("invalid argument", results[-1].error)
        self.assertFalse(self.server.alive())


if __name__ == "__main__":
    unittest.main()
