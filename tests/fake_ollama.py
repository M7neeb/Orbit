"""Kleiner Ersatz für die Ollama-API, damit Tests ohne Modell und Grafikkarte laufen."""
from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.responses import StreamingResponse

MODEL = "testmodell:latest"
app = FastAPI()
loaded: list[str] = []


@app.get("/api/version")
async def version():
    return {"version": "0.0.0-test"}


@app.get("/api/tags")
async def tags():
    return {"models": [{"name": MODEL, "size": 1}]}


@app.get("/api/ps")
async def ps():
    return {"models": [{"name": n} for n in loaded]}


@app.post("/api/chat")
async def chat(body: dict):
    if body.get("model") not in loaded:
        loaded[:] = [body.get("model")]
    last = body["messages"][-1]["content"]

    def stream():
        for part in ("Antwort auf: ", last):
            yield json.dumps({"message": {"content": part}, "done": False}) + "\n"
        yield json.dumps({"message": {"content": ""}, "done": True, "done_reason": "stop"}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")
