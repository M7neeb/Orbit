"""Talks to the program that runs the model: llama.cpp, Ollama, or anything with an OpenAI-style address.

Every program answers in its own format. stream() turns them all into the same events, so the rest of ORBIT
does not need to know which one is running.
"""
from __future__ import annotations

import base64
import json
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import AsyncIterator, Literal, Optional

import httpx

from . import net

# Long prompts can take minutes to read on a small graphics card, and Ollama says nothing meanwhile.
SILENCE_S = 600.0


class EngineError(Exception):
    """code: offline, refused, too_long, broken_off or timeout."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Connection:
    kind: Literal["ollama", "openai"]
    url: str
    key: str = ""
    # llama.cpp reports progress and takes a thinking switch; other OpenAI-style programs may refuse unknown fields.
    extras: bool = True


@dataclass
class Stats:
    prompt_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    read_per_s: Optional[float] = None
    write_per_s: Optional[float] = None
    seconds: float = 0.0
    context: int = 0
    # True when the program reported no numbers and ORBIT counted the pieces itself.
    estimated: bool = True

    def public(self) -> dict:
        return {k: round(v, 2) if isinstance(v, float) else v for k, v in asdict(self).items()}


class _Clock:
    def __init__(self, context: int):
        self.stats = Stats(context=context)
        self.started = time.monotonic()
        self.first: Optional[float] = None

    def piece(self) -> None:
        now = time.monotonic()
        self.first = self.first or now
        if self.stats.estimated:
            self.stats.output_tokens += 1
            if self.stats.output_tokens > 1 and now > self.first:
                self.stats.write_per_s = (self.stats.output_tokens - 1) / (now - self.first)

    def llama(self, timings: dict) -> None:
        s = self.stats
        s.estimated = False
        s.cached_tokens = int(timings.get("cache_n") or 0)
        s.prompt_tokens = s.cached_tokens + int(timings.get("prompt_n") or 0)
        s.output_tokens = int(timings.get("predicted_n") or 0)
        s.read_per_s = timings.get("prompt_per_second") or None
        # The first token comes with a duration of almost zero, which would show as a million tokens a second.
        s.write_per_s = (timings.get("predicted_per_second") or None) if s.output_tokens > 1 else None

    def ollama(self, last: dict) -> None:
        s = self.stats
        if "eval_count" not in last:
            return
        s.estimated = False
        s.output_tokens = int(last.get("eval_count") or 0)
        s.prompt_tokens = int(last.get("prompt_eval_count") or 0)
        s.write_per_s = _rate(last.get("eval_count"), last.get("eval_duration"))
        s.read_per_s = _rate(last.get("prompt_eval_count"), last.get("prompt_eval_duration"))

    def public(self) -> dict:
        self.stats.seconds = time.monotonic() - self.started
        return self.stats.public()


def _rate(count, nanoseconds) -> Optional[float]:
    return count / (nanoseconds / 1e9) if count and nanoseconds else None


def _arguments(raw) -> dict:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return raw if isinstance(raw, dict) else {}


def _with_pictures(message: dict, ollama: bool) -> dict:
    """A message names its pictures by their place on the disk. They are read only when it goes to the model."""
    if "pictures" not in message:
        return message
    rest = {k: v for k, v in message.items() if k != "pictures"}
    packed = []
    for one in message["pictures"]:
        try:
            packed.append((one["mime"], base64.b64encode(Path(one["path"]).read_bytes()).decode()))
        except OSError:
            continue
    if ollama:
        return {**rest, "images": [data for _, data in packed]}
    return {**rest, "content": [{"type": "text", "text": message["content"]}, *({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}} for mime, data in packed)]}


def _for_ollama(message: dict) -> dict:
    """Tool calls and results are written the OpenAI way in ORBIT; Ollama wants objects and the name of the tool."""
    if message.get("tool_calls"):
        return {**message, "tool_calls": [{"function": {"name": c["function"]["name"], "arguments": _arguments(c["function"]["arguments"])}} for c in message["tool_calls"]]}
    if message["role"] == "tool":
        return {"role": "tool", "content": message["content"], "tool_name": message.get("name", "")}
    return message


def _refusal(status: int, body: str) -> EngineError:
    try:
        error = json.loads(body).get("error")
    except (ValueError, AttributeError):
        error = body
    message = str(error.get("message") if isinstance(error, dict) else error)[:600] or f"HTTP {status}"
    if "exceed" in message.lower() and "context" in message.lower():
        return EngineError(message, "too_long")
    return EngineError(message, "refused")


async def stream(conn: Connection, messages: list[dict], *, model: str, context: int, max_tokens: int, temperature: float,
                 think: Optional[bool] = False, tools: Optional[list[dict]] = None, json_mode: bool = False,
                 silence_s: float = SILENCE_S) -> AsyncIterator[dict]:
    """Yields reading, thinking, text, tool, stats and finally one done event; raises EngineError otherwise."""
    ollama = conn.kind == "ollama"
    messages = [_with_pictures(m, ollama) for m in messages]
    if ollama:
        messages = [_for_ollama(m) for m in messages]
        path = "/api/chat"
        payload = {"model": model, "messages": messages, "stream": True, "keep_alive": "5m",
                   "options": {"temperature": temperature, "num_ctx": context, "num_predict": max_tokens}}
        if think is not None:
            # Always said out loud: Ollama lets a thinking model think unless it is told not to.
            payload["think"] = think
        if json_mode:
            payload["format"] = "json"
    else:
        path = "/v1/chat/completions"
        payload = {"model": model, "messages": messages, "stream": True, "stream_options": {"include_usage": True},
                   "temperature": temperature, "max_tokens": max_tokens}
        if conn.extras:
            payload.update(return_progress=True, timings_per_token=True, cache_prompt=True,
                           chat_template_kwargs={"enable_thinking": bool(think)})
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
    if tools:
        payload["tools"] = tools
    headers = {"Authorization": f"Bearer {conn.key}"} if conn.key else {}
    clock = _Clock(context)
    read = _read_ollama if ollama else _read_openai
    try:
        # trust_env off: a proxy set in Windows must never see a request to the model on this PC.
        async with httpx.AsyncClient(timeout=httpx.Timeout(silence_s, connect=10.0), trust_env=False, verify=net.tls()) as client:
            async with client.stream("POST", conn.url.rstrip("/") + path, json=payload, headers=headers) as response:
                if response.status_code >= 400:
                    raise _refusal(response.status_code, (await response.aread()).decode("utf-8", "replace"))
                async for event in read(response, clock):
                    yield event
    except httpx.TimeoutException as exc:
        code = "offline" if isinstance(exc, httpx.ConnectTimeout) else "timeout"
        raise EngineError("The model program did not answer in time.", code) from exc
    except httpx.ConnectError as exc:
        raise EngineError("The model program is not running.", "offline") from exc
    except httpx.HTTPError as exc:
        raise EngineError(f"The connection to the model program broke off ({type(exc).__name__}).", "broken_off") from exc


async def _read_openai(response: httpx.Response, clock: _Clock) -> AsyncIterator[dict]:
    calls: dict[int, dict] = {}
    reason = None
    said_reading = False
    async for line in response.aiter_lines():
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            chunk = json.loads(data)
        except ValueError as exc:
            raise EngineError("The model program sent something unreadable, so part of the answer is missing.", "broken_off") from exc
        if chunk.get("error"):
            raise _refusal(500, data)
        progress = chunk.get("prompt_progress")
        if progress or not said_reading:
            said_reading = True
            yield {"type": "reading", "done": int((progress or {}).get("processed") or 0), "total": int((progress or {}).get("total") or 0)}
        if chunk.get("timings"):
            clock.llama(chunk["timings"])
        elif chunk.get("usage") and clock.stats.estimated:
            clock.stats.prompt_tokens = int(chunk["usage"].get("prompt_tokens") or 0)
        choice = (chunk.get("choices") or [{}])[0]
        delta = choice.get("delta") or {}
        reason = choice.get("finish_reason") or reason
        thought, text = delta.get("reasoning_content") or delta.get("reasoning"), delta.get("content")
        for call in delta.get("tool_calls") or []:
            entry = calls.setdefault(int(call.get("index") or 0), {"id": "", "name": "", "arguments": ""})
            entry["id"] = call.get("id") or entry["id"]
            function = call.get("function") or {}
            entry["name"] = function.get("name") or entry["name"]
            entry["arguments"] += function.get("arguments") or ""
        if thought or text:
            clock.piece()
        if thought:
            yield {"type": "thinking", "text": thought}
        if text:
            yield {"type": "text", "text": text}
        if thought or text or delta.get("tool_calls"):
            yield {"type": "stats", "stats": clock.public()}
    if reason is None:
        raise EngineError("The answer broke off before it was finished.", "broken_off")
    for index, call in sorted(calls.items()):
        yield {"type": "tool", "id": call["id"] or f"call_{index}", "name": call["name"], "arguments": _arguments(call["arguments"])}
    yield {"type": "done", "reason": reason, "stats": clock.public()}


CALL, CALL_END = "<tool_call>", "</tool_call>"


def _written(text: str) -> Optional[list[dict]]:
    """The tool calls in a text, in the two ways models write them. None when it is something else."""
    calls = []
    for body in re.findall(rf"{CALL}(.*?){CALL_END}", text, re.S):
        if match := re.fullmatch(r"\s*<function=([\w.-]+)>(.*?)(?:</function>)?\s*", body, re.S):
            calls.append({"name": match[1], "arguments": {k: v.strip() for k, v in re.findall(r"<parameter=([\w.-]+)>(.*?)(?:</parameter>|(?=<parameter=)|\Z)", match[2], re.S)}})
            continue
        try:
            call = json.loads(body)
            calls.append({"name": str(call["name"]), "arguments": _arguments(call.get("arguments") or {})})
        except (ValueError, KeyError, TypeError):
            return None
    return calls or None


async def written_calls(events: AsyncIterator[dict]) -> AsyncIterator[dict]:
    """Some models write the use of a tool into their answer, and the model program lets it through as text. It becomes a call again."""
    held = said = ""
    async for event in events:
        if event["type"] == "text":
            held += event["text"]
            at = held.find(CALL)
            if at >= 0 and (said + held[:at]).count("```") % 2:
                # An example in a block of code is meant to be read.
                yield {"type": "text", "text": held}
                said, held = said + held, ""
                continue
            # The mark can arrive in pieces, so what may be its beginning waits for the rest.
            free = at if at >= 0 else len(held) - next((n for n in range(min(len(held), len(CALL) - 1), 0, -1) if held.endswith(CALL[:n])), 0)
            if free:
                yield {"type": "text", "text": held[:free]}
                said, held = said + held[:free], held[free:]
            continue
        if event["type"] == "done" and held:
            calls = _written(held)
            text = re.sub(rf"{CALL}.*?(?:{CALL_END}|\Z)", "", held, flags=re.S) if calls else held
            if text.strip():
                yield {"type": "text", "text": text}
            for number, call in enumerate(calls or []):
                yield {"type": "tool", "id": f"written_{number}", **call}
            held = ""
        yield event


def without_calls(text: str) -> str:
    """An older answer without tool calls that were left in it. The model would write its next ones the same way."""
    return re.sub(rf"{CALL}\s*(?:<function=|\{{).*?(?:{CALL_END}|\Z)", "", text, flags=re.S).strip()


async def _read_ollama(response: httpx.Response, clock: _Clock) -> AsyncIterator[dict]:
    calls = 0
    yield {"type": "reading", "done": 0, "total": 0}
    async for line in response.aiter_lines():
        if not line.strip():
            continue
        try:
            chunk = json.loads(line)
        except ValueError as exc:
            raise EngineError("The model program sent something unreadable, so part of the answer is missing.", "broken_off") from exc
        if chunk.get("error"):
            raise _refusal(500, line)
        message = chunk.get("message") or {}
        thought, text = message.get("thinking"), message.get("content")
        if thought or text:
            clock.piece()
        if thought:
            yield {"type": "thinking", "text": thought}
        if text:
            yield {"type": "text", "text": text}
        for call in message.get("tool_calls") or []:
            function = call.get("function") or {}
            yield {"type": "tool", "id": call.get("id") or f"call_{calls}", "name": function.get("name") or "",
                   "arguments": _arguments(function.get("arguments"))}
            calls += 1
        if chunk.get("done"):
            clock.ollama(chunk)
            yield {"type": "done", "reason": chunk.get("done_reason") or "stop", "stats": clock.public()}
            return
        if thought or text:
            yield {"type": "stats", "stats": clock.public()}
    raise EngineError("The answer broke off before it was finished.", "broken_off")
