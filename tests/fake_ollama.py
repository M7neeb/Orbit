"""Small stand-in for the Ollama API so tests run without a model or a GPU.

Besides the real endpoints it has /test/* endpoints that let a test put the fake into a given state
(for example "another program has a model loaded").
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
from email.parser import BytesParser
from email.policy import default as email_policy

from fastapi import FastAPI, Request, Response
from fastapi.responses import StreamingResponse

MODELS = {"testmodell:latest": 8_000_000_000, "grossmodell:latest": 20_000_000_000}
app = FastAPI()
state = {"loaded": {}, "vram_share": 1.0, "unloads": [], "chats": [], "dev_answer": None, "dev_delay": 0,
         "facts": [], "plan": None, "pc": None, "plan_asks": 0, "prompts": [], "last_messages": [], "embed_missing": False, "embeds": 0, "pulls": [],
         "pushes": [], "push_status": {}, "tg_token": None, "tg_updates": [], "tg_calls": [], "tg_status": 200}
# A few words that mean the same, so "search by meaning" can be tested without a real embedding model.
SAME_MEANING = {"prüfung": "klausur", "prüfungen": "klausur", "klausuren": "klausur", "test": "klausur", "espresso": "kaffee"}


def vector(text: str) -> list[float]:
    values = [0.0] * 64
    for word in re.findall(r"\w{3,}", text.lower()):
        word = SAME_MEANING.get(word, word)
        values[int(hashlib.md5(word.encode()).hexdigest(), 16) % 64] += 1.0
    return values


@app.post("/api/embed")
async def embed(body: dict):
    from fastapi.responses import JSONResponse
    if state["embed_missing"]:
        return JSONResponse({"error": f"model \"{body.get('model')}\" not found, try pulling it first"}, status_code=404)
    texts = body["input"] if isinstance(body["input"], list) else [body["input"]]
    state["embeds"] += len(texts)
    return {"model": body.get("model"), "embeddings": [vector(t) for t in texts]}


@app.post("/api/pull")
async def pull(body: dict):
    state["pulls"].append(body.get("model"))
    state["embed_missing"] = False
    return {"status": "success"}


@app.get("/api/version")
async def version():
    return {"version": "0.0.0-test"}


@app.get("/api/tags")
async def tags():
    return {"models": [{"name": n, "size": s} for n, s in MODELS.items()]}


@app.get("/api/ps")
async def ps():
    return {"models": [{"name": n, "size": s, "size_vram": int(s * state["vram_share"])} for n, s in state["loaded"].items()]}


@app.post("/api/generate")
async def generate(body: dict):
    if body.get("keep_alive") == 0:
        state["loaded"].pop(body.get("model"), None)
        state["unloads"].append(body.get("model"))
    return {"done": True}


@app.post("/api/chat")
async def chat(body: dict):
    model = body.get("model")
    state["chats"].append({"model": model, "loaded_before": sorted(state["loaded"]), "num_ctx": body.get("options", {}).get("num_ctx")})
    state["loaded"][model] = MODELS.get(model, 1)
    last = body["messages"][-1]["content"]
    prefix = "Antwort auf: "
    system = body["messages"][0]["content"] if body["messages"][0]["role"] == "system" else ""
    state["prompts"].append(system)
    if body.get("format") != "json":
        state["last_messages"] = [m["content"] for m in body["messages"]]
    if body.get("format") == "json" and "ORBIT-Langzeitgedächtnis" in system:
        await asyncio.sleep(state["dev_delay"])
        prefix, last = "", json.dumps({"fakten": state["facts"]})
    elif body.get("format") == "json" and "ORBIT-Planer" in system:
        state["plan_asks"] += 1
        state["plan_messages"] = [m["content"] for m in body["messages"]]
        prefix, last = "", json.dumps(state["plan"] or {"aktion": "keine"})
    elif body.get("format") == "json" and "PC-Aktion von ORBIT" in system:
        prefix, last = "", json.dumps(state["pc"] or {"action": "none"})
    elif body.get("format") == "json":
        # Self-development asks for JSON: answer with what the test set up, after "thinking" a while.
        await asyncio.sleep(state["dev_delay"])
        if state["dev_answer"] is not None:
            prefix, last = "", json.dumps(state["dev_answer"])

    def stream():
        for part in (prefix, last):
            yield json.dumps({"message": {"content": part}, "done": False}) + "\n"
        yield json.dumps({"message": {"content": ""}, "done": True, "done_reason": "stop"}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.post("/test/state")
async def set_state(body: dict):
    if "loaded" in body:
        state["loaded"] = {n: MODELS.get(n, 1) for n in body["loaded"]}
    if "vram_share" in body:
        state["vram_share"] = body["vram_share"]
    if "tg_update" in body:
        state["tg_updates"].append({**body["tg_update"], "update_id": len(state["tg_updates"]) + 1})
    for key in ("dev_answer", "dev_delay", "facts", "embed_missing", "plan", "pc", "push_status", "tg_token", "tg_status"):
        if key in body:
            state[key] = body[key]
    if body.get("reset"):
        state["unloads"].clear()
        state["chats"].clear()
        state["dev_answer"], state["dev_delay"] = None, 0
        state["facts"], state["embed_missing"] = [], False
        state["plan"], state["plan_asks"], state["pc"] = None, 0, None
        state["prompts"].clear()
        state["pulls"].clear()
        state["pushes"].clear()
        state["push_status"] = {}
        state["tg_token"], state["tg_status"] = None, 200
        state["tg_updates"].clear()
        state["tg_calls"].clear()
    return state


@app.get("/test/state")
async def get_state():
    return state


@app.post("/test/push/{name}")
async def push_service(name: str, request: Request):
    """Stands in for Apple's and Google's push services: keeps the encrypted body for the test to open."""
    status = state["push_status"].get(name, 201)
    if status < 300:
        state["pushes"].append({"name": name, "body": base64.b64encode(await request.body()).decode(),
                                "headers": {k.lower(): v for k, v in request.headers.items()}})
    return Response(status_code=status)


@app.post("/tg/bot{token}/{method}")
async def telegram(token: str, method: str, request: Request):
    """Stands in for Telegram's Bot API. Long polls return within a second so tests stay quick."""
    if state["tg_status"] != 200:
        return Response(status_code=state["tg_status"])
    if token != state["tg_token"]:
        return Response('{"ok":false,"error_code":401,"description":"Unauthorized"}', status_code=401, media_type="application/json")
    raw = await request.body()
    if request.headers.get("content-type", "").startswith("multipart/form-data"):
        # sendPhoto: keep the text fields and how big the upload was.
        form = BytesParser(policy=email_policy).parsebytes(b"Content-Type: " + request.headers["content-type"].encode() + b"\r\n\r\n" + raw)
        parts = {p.get_param("name", header="content-disposition"): p.get_payload(decode=True) for p in form.iter_parts()}
        body = {k: v.decode() for k, v in parts.items() if k != "photo"}
        body["size"] = len(parts.get("photo") or b"")
    else:
        body = json.loads(raw) if raw else {}
    if method == "getMe":
        return {"ok": True, "result": {"id": 1, "is_bot": True, "first_name": "ORBIT", "username": "orbit_test_bot"}}
    if method == "getUpdates":
        for _ in range(10):
            new = [u for u in state["tg_updates"] if u["update_id"] >= (body.get("offset") or 0)]
            if new or state["tg_status"] != 200:
                break
            await asyncio.sleep(0.1)
        return {"ok": True, "result": new}
    state["tg_calls"].append({"method": method, "body": body})
    return {"ok": True, "result": {"message_id": len(state["tg_calls"])} if method == "sendMessage" else True}
