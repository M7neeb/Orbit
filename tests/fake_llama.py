"""Stands in for llama-server so tests run without a model. The file in ORBIT_FAKE_LLAMA steers it:

pieces: the answer in pieces (default: repeats the question), pause: seconds between pieces, reading: progress steps,
die_after: ends the program after that many pieces, refuse_after: refuses once that many rounds of tools are done, tools: tool calls to make, one list per question
(a text instead of a list is written into the answer, as some models do),
context: size it accepts, counted in words. Every question is written to "asked" next to the file.
"""
from __future__ import annotations

import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ARGS = sys.argv[1:]
STATE = Path(os.environ["ORBIT_FAKE_LLAMA"])
SPEED = {"--ubatch-size": 40.0}


def option(name: str) -> str:
    return ARGS[ARGS.index(name) + 1]


def state() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8"))


if state().get("no_room"):
    print("0.01.000 E alloc_tensor_range: failed to allocate CPU buffer of size 27000000000", flush=True)
    sys.exit(1)
if "--moe-cache-fit" in ARGS:
    print("error: invalid argument: --moe-cache-fit", flush=True)
    sys.exit(1)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        body = {"default_generation_settings": {"n_ctx": int(option("--ctx-size"))}} if self.path == "/props" else {"status": "ok"}
        self.wfile.write(json.dumps(body).encode())

    def send(self, **chunk):
        self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        self.wfile.flush()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        now = state()
        if self.path.startswith("/slots/0?action="):
            action, path = self.path.split("=")[1], Path(option("--slot-save-path"), body["filename"])
            with STATE.with_name("slots").open("a", encoding="utf-8") as fh:
                fh.write(action + "\n")
            good = path.name == body["filename"] and (action == "save" or path.read_bytes() == b"what was read")
            if action == "save":
                path.write_bytes(b"what was read")
            self.send_response(200 if good else 400)
            self.end_headers()
            self.wfile.write(b"{}")
            return
        words = sum(len(str(m.get("content") or "").split()) for m in body["messages"])
        with STATE.with_name("asked").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"key_ok": self.headers.get("Authorization") == "Bearer " + os.environ["LLAMA_API_KEY"], **body}) + "\n")
        if words > now.get("context", 10 ** 9):
            self.send_response(400)
            self.end_headers()
            self.wfile.write(json.dumps({"error": {"message": f"request ({words} tokens) exceeds the available context size"}}).encode())
            return
        if sum(1 for m in body["messages"] if m.get("tool_calls")) >= now.get("refuse_after", 10 ** 9):
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b'{"error": {"message": "out of memory"}}')
            return
        self.send_response(200)
        self.end_headers()
        speed = next((v for k, v in SPEED.items() if k in ARGS), 10.0)
        timings = {"cache_n": 0, "prompt_n": words, "prompt_per_second": 200.0, "predicted_per_second": speed}
        steps = now.get("reading", 2)
        for n in range(steps + 1):
            self.send(choices=[{"delta": {"content": None}}], prompt_progress={"total": words, "processed": words * n // steps, "cache": 0})
            time.sleep(now.get("pause", 0))
        rounds = sum(1 for m in body["messages"] if m.get("tool_calls"))
        calls = now.get("tools", [])[rounds:rounds + 1]
        if calls and isinstance(calls[0], str):
            for at in range(0, len(calls[0]), 7):
                self.send(choices=[{"delta": {"content": calls[0][at:at + 7]}}])
            self.send(choices=[{"delta": {}, "finish_reason": "stop"}])
        elif calls and body.get("tools"):
            self.send(choices=[{"delta": {"tool_calls": [{"index": i, "id": f"c{rounds}{i}", "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])}}
                                                         for i, c in enumerate(calls[0])]}}])
            self.send(choices=[{"delta": {}, "finish_reason": "tool_calls"}])
        else:
            for n, piece in enumerate(now.get("pieces") or ["Answer to: ", str(body["messages"][-1]["content"]).split("</notes>\n\n")[-1][-200:]], 1):
                self.send(choices=[{"delta": {"content": piece}}], timings={**timings, "predicted_n": n + 1})
                if n == now.get("die_after"):
                    os._exit(3)
                time.sleep(now.get("pause", 0))
            self.send(choices=[{"delta": {}, "finish_reason": "stop"}])
        self.wfile.write(b"data: [DONE]\n\n")

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except ConnectionError:
            self.close_connection = True

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(option("--port"))), Handler).serve_forever()
