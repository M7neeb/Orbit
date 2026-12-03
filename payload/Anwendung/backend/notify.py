"""Sends due reminders to phones and Telegram. Each channel keeps its own record, so nothing comes twice
and a channel that could not deliver tries again next round."""
from __future__ import annotations

import datetime as dt
import sqlite3
from typing import Callable

from . import planner as plan

LIST_MISSED = 3


def messages(found: dict) -> list[dict]:
    """One message per due reminder; missed ones as a single summary (or as themselves when only one)."""
    out = [_single(item) for item in found["due"]]
    missed = found["missed"]
    if len(missed) == 1:
        out.append({**_single(missed[0]), "body": "Verpasst · " + missed[0]["text"]})
    elif missed:
        names = [m["title"] for m in missed[:LIST_MISSED]]
        if len(missed) > LIST_MISSED:
            names.append(f"und {len(missed) - LIST_MISSED} weitere")
        out.append({"title": f"{len(missed)} Erinnerungen verpasst", "body": ", ".join(names), "tag": "missed", "url": "/",
                    "items": missed})
    return out


def _single(item: dict) -> dict:
    return {"title": item["title"], "body": item["text"], "tag": f"rem-{item['kind']}-{item['id']}",
            "url": f"/?reminder={item['kind']}:{item['id']}", "kind": item["kind"], "id": item["id"], "items": [item]}


def tick(con: sqlite3.Connection, now: dt.datetime, morning: str, lead: int,
         senders: dict[str, Callable[[sqlite3.Connection, dict], bool]]) -> None:
    """senders: channel -> send(con, message) returning True when delivered. Only ready channels are passed."""
    for channel, send in senders.items():
        for message in messages(plan.due_reminders(con, now, morning, lead, channel=channel)):
            if send(con, message):
                plan.mark_sent(con, channel, message["items"], now)
