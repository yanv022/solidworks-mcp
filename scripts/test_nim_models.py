"""Prüft gegen das laufende Web-Backend (echtes NIM), welche Modelle Tool-Calling zuverlässig können.

Aufruf: uv run python scripts/test_nim_models.py [modell ...]
Der Test ruft nur das harmlose Tool list_duct_presets auf (kein SolidWorks nötig).
"""
import json
import sys
import time

import httpx

DEFAULT = [
    "nvidia/nemotron-3.5-lightning-30b-a3b",
    "nvidia/nemotron-3.5-bolt-e4b",
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
]
PROMPT = "Welche Kanaltypen gibt es und welche Standardmaße haben sie? Nutze dafür das passende Tool."


def run(model: str) -> str:
    t0 = time.time()
    events: list[tuple[str, dict]] = []
    try:
        with httpx.stream("POST", "http://127.0.0.1:8000/api/chat", timeout=180,
                          json={"model": model, "messages": [{"role": "user", "content": PROMPT}]}) as r:
            event = None
            for line in r.iter_lines():
                if line.startswith("event: "):
                    event = line[7:]
                elif line.startswith("data: ") and event:
                    events.append((event, json.loads(line[6:])))
    except Exception as exc:  # noqa: BLE001
        return f"AUSNAHME {type(exc).__name__}: {exc}"
    names = [e for e, _ in events]
    called = [d["name"] for e, d in events if e == "tool_call"]
    err = next((d["message"] for e, d in events if e == "error"), None)
    text = next((d["text"] for e, d in events if e == "text"), "")
    verdict = "OK " if "list_duct_presets" in called and "done" in names else "NEIN"
    return f"{verdict} {time.time() - t0:5.1f}s tools={called} fehler={err and err[:140]} text={text[:70]!r}"


if __name__ == "__main__":
    for m in sys.argv[1:] or DEFAULT:
        print(f"{m:48s} {run(m)}", flush=True)
