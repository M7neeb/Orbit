"""Small stand-in for the Ollama API so tests run without a model or a GPU.

Besides the real endpoints it has /test/* endpoints that let a test put the fake into a given state
(for example "another program has a model loaded").
"""
from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.responses import StreamingResponse

MODELS = {"testmodell:latest": 8_000_000_000, "grossmodell:latest": 20_000_000_000}
app = FastAPI()
state = {"loaded": {}, "vram_share": 1.0, "unloads": [], "chats": []}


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

    def stream():
        for part in ("Antwort auf: ", last):
            yield json.dumps({"message": {"content": part}, "done": False}) + "\n"
        yield json.dumps({"message": {"content": ""}, "done": True, "done_reason": "stop"}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.post("/test/state")
async def set_state(body: dict):
    if "loaded" in body:
        state["loaded"] = {n: MODELS.get(n, 1) for n in body["loaded"]}
    if "vram_share" in body:
        state["vram_share"] = body["vram_share"]
    if body.get("reset"):
        state["unloads"].clear()
        state["chats"].clear()
    return state


@app.get("/test/state")
async def get_state():
    return state
