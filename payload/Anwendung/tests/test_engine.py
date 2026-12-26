"""The client for local model programs, fed with lines recorded from a real llama-server and from Ollama."""
from __future__ import annotations

import asyncio
import json
import socket
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import engine  # noqa: E402

TIMINGS = {"cache_n": 15, "prompt_n": 1500, "prompt_ms": 10550.19, "prompt_per_second": 142.2,
           "predicted_n": 30, "predicted_ms": 5785.46, "predicted_per_second": 5.01}


def chunk(delta=None, finish=None, **more):
    return {"choices": [{"index": 0, "finish_reason": finish, "delta": delta or {}}], "object": "chat.completion.chunk", **more}


def progress(processed):
    return chunk({"role": "assistant", "content": None},
                 prompt_progress={"total": 1515, "cache": 15, "processed": processed, "time_ms": 10})


END = {"choices": [], "usage": {"prompt_tokens": 1515, "completion_tokens": 30, "prompt_tokens_details": {"cached_tokens": 15}}, "timings": TIMINGS}


def tool_piece(arguments, **first):
    call = {"index": 0, "function": {"arguments": arguments}}
    if first:
        call.update(id=first["id"], type="function")
        call["function"]["name"] = first["name"]
    return chunk({"tool_calls": [call]})


class Raw(str):
    """A line that is sent as it is."""


class Program:
    """A model program that says exactly the given lines."""

    def __init__(self, lines=(), status=200, body=None, hang=0.0, done=True):
        outer = self
        self.asked = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                outer.asked.append({"path": self.path, "key": self.headers.get("Authorization"), "body": json.loads(raw)})
                self.send_response(status)
                self.end_headers()
                if body is not None:
                    self.wfile.write(json.dumps(body).encode())
                    return
                sse = self.path.startswith("/v1/")
                for line in lines:
                    text = line if isinstance(line, Raw) else json.dumps(line)
                    self.wfile.write((f"data: {text}\n\n" if sse else text + "\n").encode())
                    self.wfile.flush()
                time.sleep(hang)
                if sse and done:
                    self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()


def run(conn, **options):
    options = {"model": "m", "context": 8192, "max_tokens": 100, "temperature": 0.6, **options}

    async def collect():
        return [e async for e in engine.stream(conn, [{"role": "user", "content": "hi"}], **options)]

    return asyncio.run(collect())


def kinds(events, kind):
    return [e for e in events if e["type"] == kind]


class OpenAITest(unittest.TestCase):
    def ask(self, lines, *, options=None, **program):
        with Program(lines, **program) as p:
            events = run(engine.Connection("openai", p.url, "secret"), **(options or {}))
            self.asked = p.asked[0]
        return events

    def test_progress_text_and_speed_are_the_reported_ones(self):
        events = self.ask([progress(15), progress(527), progress(1515), chunk({"content": "Hel"}, timings={**TIMINGS, "predicted_n": 1}),
                           chunk({"content": "lo"}, timings=TIMINGS), chunk(finish="stop"), END])
        self.assertEqual([(e["done"], e["total"]) for e in kinds(events, "reading")], [(15, 1515), (527, 1515), (1515, 1515)])
        self.assertEqual("".join(e["text"] for e in kinds(events, "text")), "Hello")
        done = events[-1]
        self.assertEqual((done["type"], done["reason"]), ("done", "stop"))
        stats = done["stats"]
        self.assertEqual((stats["prompt_tokens"], stats["cached_tokens"], stats["output_tokens"], stats["context"]), (1515, 15, 30, 8192))
        self.assertEqual((stats["read_per_s"], stats["write_per_s"], stats["estimated"]), (142.2, 5.01, False))
        self.assertEqual(self.asked["path"], "/v1/chat/completions")
        self.assertEqual(self.asked["key"], "Bearer secret")
        self.assertIs(self.asked["body"]["return_progress"], True)
        self.assertEqual(self.asked["body"]["chat_template_kwargs"], {"enable_thinking": False})

    def test_the_first_token_never_shows_an_absurd_speed(self):
        # The real server reports 0.001 ms for the first token.
        events = self.ask([chunk({"content": "Hi"}, timings={**TIMINGS, "predicted_n": 1, "predicted_ms": 0.001, "predicted_per_second": 1000000.0}),
                           chunk(finish="stop"), END])
        self.assertIsNone(kinds(events, "stats")[0]["stats"]["write_per_s"])

    def test_thinking_stays_apart_from_the_answer(self):
        events = self.ask([chunk({"reasoning_content": "hmm"}), chunk({"content": "Yes"}), chunk(finish="stop"), END], options={"think": True})
        self.assertEqual([e["text"] for e in kinds(events, "thinking")], ["hmm"])
        self.assertEqual([e["text"] for e in kinds(events, "text")], ["Yes"])
        self.assertEqual(self.asked["body"]["chat_template_kwargs"], {"enable_thinking": True})

    def test_a_tool_call_is_joined_from_its_pieces(self):
        events = self.ask([tool_piece("{", id="a1", name="task_add"), tool_piece('"title":"mi'), tool_piece('lk"}'), chunk(finish="tool_calls"), END])
        self.assertEqual(kinds(events, "tool"), [{"type": "tool", "id": "a1", "name": "task_add", "arguments": {"title": "milk"}}])
        self.assertEqual(events[-1]["reason"], "tool_calls")

    def test_an_unreadable_piece_is_not_passed_off_as_a_whole_answer(self):
        for kind in ("openai", "ollama"):
            first = chunk({"content": "Hello "}) if kind == "openai" else {"message": {"content": "Hello "}}
            with self.subTest(kind), Program([first, Raw('{"choices":[{"delta":{"content":"world"}}]'), chunk(finish="stop")]) as p:
                with self.assertRaises(engine.EngineError) as caught:
                    run(engine.Connection(kind, p.url))
                self.assertEqual(caught.exception.code, "broken_off")

    def test_broken_tool_arguments_do_not_crash(self):
        for broken in ('{"title": "mi', "[1]", ""):
            events = self.ask([tool_piece(broken, id="a1", name="task_add"), chunk(finish="tool_calls"), END])
            self.assertEqual(kinds(events, "tool")[0]["arguments"], {})

    def test_a_program_without_numbers_gets_an_estimate_marked_as_one(self):
        events = self.ask([chunk({"content": "a"}), chunk({"content": "b"}), chunk(finish="stop")])
        self.assertEqual(kinds(events, "reading"), [{"type": "reading", "done": 0, "total": 0}])
        self.assertTrue(events[-1]["stats"]["estimated"])
        self.assertEqual(events[-1]["stats"]["output_tokens"], 2)

    def test_an_answer_that_breaks_off_is_an_error(self):
        with self.assertRaises(engine.EngineError) as caught:
            self.ask([chunk({"content": "Hel"})], done=False)
        self.assertEqual(caught.exception.code, "broken_off")

    def test_a_question_that_does_not_fit(self):
        body = {"error": {"code": 400, "message": "request (9120 tokens) exceeds the available context size (8192 tokens), try increasing it",
                          "type": "exceed_context_size_error"}}
        with self.assertRaises(engine.EngineError) as caught:
            self.ask([], status=400, body=body)
        self.assertEqual(caught.exception.code, "too_long")

    def test_an_error_in_the_middle_of_the_stream(self):
        with self.assertRaises(engine.EngineError) as caught:
            self.ask([chunk({"content": "Hel"}), {"error": {"message": "out of memory"}}])
        self.assertEqual(caught.exception.code, "refused")
        self.assertIn("out of memory", str(caught.exception))

    def test_other_openai_programs_are_not_sent_llama_options(self):
        with Program([chunk({"content": "a"}), chunk(finish="stop")]) as p:
            run(engine.Connection("openai", p.url, "", extras=False))
        self.assertNotIn("return_progress", p.asked[0]["body"])
        self.assertNotIn("chat_template_kwargs", p.asked[0]["body"])
        self.assertIsNone(p.asked[0]["key"])


class OllamaTest(unittest.TestCase):
    LAST = {"message": {"content": ""}, "done": True, "done_reason": "stop", "prompt_eval_count": 200, "prompt_eval_duration": 2_000_000_000,
            "eval_count": 40, "eval_duration": 4_000_000_000}

    def ask(self, lines, *, options=None, **program):
        with Program(lines, **program) as p:
            events = run(engine.Connection("ollama", p.url), **(options or {}))
            self.asked = p.asked[0]
        return events

    def test_durations_become_the_same_numbers(self):
        events = self.ask([{"message": {"content": "Hi"}, "done": False}, self.LAST])
        # Ollama says nothing while it reads, so there is no percent to show.
        self.assertEqual(kinds(events, "reading"), [{"type": "reading", "done": 0, "total": 0}])
        stats = events[-1]["stats"]
        self.assertEqual((stats["prompt_tokens"], stats["output_tokens"], stats["read_per_s"], stats["write_per_s"]), (200, 40, 100.0, 10.0))
        self.assertEqual(self.asked["path"], "/api/chat")
        self.assertEqual(self.asked["body"]["options"]["num_ctx"], 8192)
        self.assertIs(self.asked["body"]["think"], False)

    def test_tools_and_thinking(self):
        call = {"message": {"content": "", "thinking": "hm", "tool_calls": [{"function": {"name": "weather", "arguments": {"day": "today"}}}]}, "done": False}
        events = self.ask([call, self.LAST], options={"think": True, "tools": [{"type": "function"}]})
        self.assertEqual(kinds(events, "thinking")[0]["text"], "hm")
        self.assertEqual((kinds(events, "tool")[0]["name"], kinds(events, "tool")[0]["arguments"]), ("weather", {"day": "today"}))
        self.assertIs(self.asked["body"]["think"], True)

    def test_json_mode(self):
        self.ask([{"message": {"content": "{}"}, "done": False}, self.LAST], options={"json_mode": True})
        self.assertEqual(self.asked["body"]["format"], "json")

    def test_errors(self):
        with self.assertRaises(engine.EngineError) as caught:
            self.ask([{"error": "model not found"}])
        self.assertEqual(caught.exception.code, "refused")
        with self.assertRaises(engine.EngineError) as caught:
            self.ask([{"message": {"content": "Hi"}, "done": False}])
        self.assertEqual(caught.exception.code, "broken_off")


class NobodyThereTest(unittest.TestCase):
    def test_offline(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        with self.assertRaises(engine.EngineError) as caught:
            run(engine.Connection("openai", f"http://127.0.0.1:{port}"))
        self.assertEqual(caught.exception.code, "offline")

    def test_silence_is_a_timeout(self):
        with Program([chunk({"content": "a"})], hang=1.5) as p, self.assertRaises(engine.EngineError) as caught:
            run(engine.Connection("openai", p.url), silence_s=0.3)
        self.assertEqual(caught.exception.code, "timeout")


class WrittenCallsTest(unittest.TestCase):
    """What Qwen 4 wrote into its answer when it meant to use a tool."""
    READ = "<tool_call>\n<function=brain_read>\n<parameter=name>\nPersonal\\My Life (2026).txt\n</parameter>\n<parameter=from_line>\n1\n</parameter>\n</function>\n</tool_call>"

    def run_through(self, text, size=5):
        async def go():
            async def events():
                for at in range(0, len(text), size):
                    yield {"type": "text", "text": text[at:at + size]}
                yield {"type": "done", "reason": "stop", "stats": {}}
            return [e async for e in engine.written_calls(events())]
        out = asyncio.run(go())
        self.assertEqual(out[-1]["type"], "done")
        return "".join(e["text"] for e in out if e["type"] == "text"), [(e["name"], e["arguments"]) for e in out if e["type"] == "tool"]

    def test_becomes_calls_again_however_it_arrives(self):
        read = ("brain_read", {"name": "Personal\\My Life (2026).txt", "from_line": "1"})
        for size in (1, 5, 4000):
            self.assertEqual(self.run_through("Let me look.\n" + self.READ + self.READ, size), ("Let me look.\n", [read, read]))
        self.assertEqual(self.run_through('<tool_call>\n{"name": "task_list", "arguments": {"day": "today"}}\n</tool_call>'), ("", [("task_list", {"day": "today"})]))

    def test_other_text_stays_as_it_is(self):
        for text in ("a < b and <tool", "A `<tool_call>` marks it.", "```\n" + self.READ + "\n```\nThat is how it looks.", "<tool_call>not a call</tool_call>", "<tool_call>\n<function=brain_read>"):
            for size in (1, 5, 4000):
                self.assertEqual(self.run_through(text, size), (text, []))

    def test_leaves_older_answers_without_calls(self):
        self.assertEqual(engine.without_calls("I look.\n\n" + self.READ + self.READ), "I look.")
        self.assertEqual(engine.without_calls(self.READ[:-20]), "")
        self.assertEqual(engine.without_calls("The mark <tool_call> starts it."), "The mark <tool_call> starts it.")


if __name__ == "__main__":
    unittest.main()
