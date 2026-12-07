"""Minimaler OpenAI-kompatibler Fake-Server, um das Web-Backend ohne NVIDIA-Key zu testen.

Erste Runde: ruft das Tool list_duct_presets auf. Nach dem Tool-Ergebnis: Textantwort.
Start: uv run python scripts/fake_nim.py   (Port 8765)
"""
import json
import time

import uvicorn
from fastapi import FastAPI, Request

app = FastAPI()


@app.get("/v1/models")
async def models() -> dict:
    return {"object": "list", "data": [{"id": "fake/test-model", "object": "model"}]}


@app.post("/v1/chat/completions")
async def completions(request: Request) -> dict:
    body = await request.json()
    msgs = body["messages"]
    if msgs[-1]["role"] == "tool":
        message = {"role": "assistant", "content": "Fertig: Presets gelesen -> " + msgs[-1]["content"][:60]}
        finish = "stop"
    else:
        message = {"role": "assistant", "content": None, "tool_calls": [{
            "id": "call_1", "type": "function",
            "function": {"name": "list_duct_presets", "arguments": json.dumps({})}}]}
        finish = "tool_calls"
    return {"id": "x", "object": "chat.completion", "created": int(time.time()), "model": body["model"],
            "choices": [{"index": 0, "message": message, "finish_reason": finish}]}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
