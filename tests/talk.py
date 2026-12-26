"""Says something in ORBIT's chat and collects what came of it."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field

PHONE = "pc.tail1.ts.net"


@dataclass
class Answer:
    http: int = 200
    status: str = ""
    error: str = ""
    text: str = ""
    steps: list[dict] = field(default_factory=list)
    asks: list[dict] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)

    @property
    def step(self) -> dict:
        return self.steps[-1]

    @property
    def result(self) -> str:
        """What the last tool told the model."""
        return self.step["detail"]

    @property
    def ask(self) -> dict:
        assert len(self.asks) == 1, self
        return self.asks[0]


def say(orbit, api, message: str, *calls: tuple[str, dict], chat: str = "main", cookie: str | None = None) -> Answer:
    """The model behind it uses the given tools once and then repeats what the last one said."""
    orbit.fake({"tool_calls": [list(c) for c in calls] or None})
    headers = {"Content-Type": "application/json", **({"Host": PHONE, "Cookie": cookie} if cookie else {})}
    request = urllib.request.Request(api.url + "/api/chat/stream", json.dumps({"message": message, "conversation_id": chat}).encode(), headers)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            events = [json.loads(line) for line in response]
    except urllib.error.HTTPError as exc:
        return Answer(exc.code, "refused", json.loads(exc.read())["detail"])
    out, steps = Answer(), {}
    for event in events:
        if event["type"] == "text":
            out.text += event["text"]
        elif event["type"] == "step":
            steps[event["step"]["id"]] = event["step"]
        elif event["type"] == "ask":
            out.asks.append(event["ask"])
        elif event["type"] == "sources":
            out.sources = event["sources"]
    out.steps = list(steps.values())
    out.status, out.error = events[-1]["status"], events[-1]["error"] or ""
    return out


def known(orbit) -> str:
    """The notes ORBIT put in front of the last question."""
    return next(m for m in reversed(orbit.fake()["last_messages"]) if m.startswith("<notes>")).split("</notes>")[0]


def offered(orbit) -> dict[str, dict]:
    """The tools the model could use for the last question."""
    return {t["function"]["name"]: t["function"] for t in orbit.fake()["last_body"].get("tools") or []}
