"""What the brain on the home screen is made of: only things ORBIT really holds, with the day each one was made."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, datetime

from fastapi import APIRouter, Request

from . import brains, planner
from . import main as orbit

router = APIRouter()
GROUPS = ({"id": "chats", "name": "Chats"}, {"id": "facts", "name": "Memory"}, {"id": "notes", "name": "Notes"},
          {"id": "plans", "name": "Tasks and dates"}, {"id": "projects", "name": "Projects"})
# More dots than this only cost graphics power; the counts next to the brain stay complete.
MOST_NODES = 20_000
# The newest answers that used a note tie their chat to it.
MOST_TIES = 2_000


def init(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS brain_days (day TEXT PRIMARY KEY, notes INTEGER NOT NULL, links INTEGER NOT NULL, parts INTEGER NOT NULL)")


def day_of(stamp: str | None) -> str:
    """The local day. Older rows and calendar entries are not all written the same way."""
    try:
        moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return date.today().isoformat()
    return (moment.astimezone() if moment.tzinfo else moment).date().isoformat()


def paragraphs(text: str | None) -> int:
    return sum(1 for part in re.split(r"\n\s*\n", text or "") if part.strip())


def collect(con: sqlite3.Connection) -> dict:
    nodes: list[dict] = []

    def add(group: str, key, title: str, made: str | None, parts: list | None = None) -> None:
        nodes.append({"id": f"{group}:{key}", "group": group, "title": (title or "").strip()[:80] or "Untitled", "born": day_of(made), "parts": parts or []})

    messages: dict[str, dict[str, int]] = {}
    for row in con.execute("SELECT conversation_id, substr(created_at,1,13) hour, MIN(created_at) stamp, COUNT(*) n FROM messages "
                           "WHERE status!='running' GROUP BY conversation_id, hour"):
        days = messages.setdefault(row["conversation_id"], {})
        day = day_of(row["stamp"])
        days[day] = days.get(day, 0) + row["n"]
    for row in con.execute("SELECT id,title,created_at FROM conversations"):
        add("chats", row["id"], row["title"], row["created_at"], sorted(messages.get(row["id"], {}).items()))
    links = []
    for row in con.execute("SELECT id,text,conversation_id,created_at FROM memories"):
        add("facts", row["id"], row["text"], row["created_at"])
        links.append((f"facts:{row['id']}", f"chats:{row['conversation_id']}"))
    for row in con.execute("SELECT id,name,created_at FROM plan_projects"):
        add("projects", row["id"], row["name"], row["created_at"])
    for row in con.execute("SELECT id,title,body,project_id,created_at FROM plan_notes"):
        count, made = paragraphs(row["body"]), day_of(row["created_at"])
        add("notes", row["id"], row["title"] or planner.first_words(row["body"] or ""), row["created_at"], [(made, count)] if count else [])
        links.append((f"notes:{row['id']}", f"projects:{row['project_id']}"))
    for row in con.execute("SELECT id,title,project_id,created_at FROM plan_tasks"):
        add("plans", f"t{row['id']}", row["title"], row["created_at"])
        links.append((f"plans:t{row['id']}", f"projects:{row['project_id']}"))
    # Only what was made in ORBIT: a synced school timetable is not something it remembers.
    for row in con.execute("SELECT id,title,created_at FROM plan_events WHERE calendar IS NULL"):
        add("plans", f"e{row['id']}", row["title"], row["created_at"])

    bodies, regions, more, pairs = brains.dots(con)
    nodes += more
    links += pairs
    ties = {}
    for row in con.execute("SELECT conversation_id,used FROM messages WHERE used LIKE '%notes:b%' ORDER BY id DESC LIMIT ?", (MOST_TIES,)):
        ties.update({(f"chats:{row['conversation_id']}", item["id"]): None for item in json.loads(row["used"]) if item["id"].startswith("notes:b")})
    links += ties
    known = {n["id"] for n in nodes}
    links = [pair for pair in links if pair[0] in known and pair[1] in known]
    totals = {"notes": len(nodes), "links": len(links), "parts": sum(n for node in nodes for _, n in node["parts"])}
    shape = orbit.settings.get("own_shape")
    bodies = [{"id": "own", "name": "ORBIT", "color": "white", "shape": shape if shape in brains.SHAPES else "brain"}, *bodies]
    groups = [*({**g, "body": "own"} for g in GROUPS), *regions]
    counts = {g["id"]: 0 for g in groups}
    home = {g["id"]: g["body"] for g in groups}
    sizes = {b["id"]: {"notes": 0, "links": 0, "parts": 0} for b in bodies}
    of = {}
    for node in nodes:
        counts[node["group"]] += 1
        of[node["id"]] = size = sizes[home[node["group"]]]
        size["notes"] += 1
        size["parts"] += sum(n for _, n in node["parts"])
    for a, _ in links:
        of[a]["links"] += 1
    if len(nodes) > MOST_NODES:
        nodes = sorted(nodes, key=lambda n: n["born"], reverse=True)[:MOST_NODES]
        known = {n["id"] for n in nodes}
        links = [pair for pair in links if pair[0] in known and pair[1] in known]
    return {"bodies": [{**b, "totals": sizes[b["id"]]} for b in bodies], "groups": [{**g, "count": counts[g["id"]]} for g in groups], "nodes": sorted(nodes, key=lambda n: (n["born"], n["id"])),
            "links": links, "totals": totals}


def record_day(con: sqlite3.Connection, totals: dict) -> None:
    """The size on each day, so the past stays right even after something is deleted."""
    con.execute("INSERT OR REPLACE INTO brain_days(day,notes,links,parts) VALUES(?,?,?,?)",
                (date.today().isoformat(), totals["notes"], totals["links"], totals["parts"]))


def record_if_new_day() -> None:
    with orbit.db() as con:
        if not con.execute("SELECT 1 FROM brain_days WHERE day=?", (date.today().isoformat(),)).fetchone():
            record_day(con, collect(con)["totals"])


@router.get("/api/brain")
def brain_get(request: Request):
    with orbit.db() as con:
        found = collect(con)
        record_day(con, found["totals"])
        days = [list(r) for r in con.execute("SELECT day,notes,links,parts FROM brain_days ORDER BY day")]
    return {**found, "days": days}
