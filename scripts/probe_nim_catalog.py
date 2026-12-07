"""Probiert alle Chat-Modelle des NIM-Katalogs mit einem winzigen Tool-Call-Test (Key aus NVIDIA_API_KEY).

Ergebnis pro Modell: erreichbar? liefert es einen Tool-Call? Dauer. Läuft parallel mit kurzem Timeout.
"""
import concurrent.futures as cf
import os
import sys
import time

from openai import OpenAI

SKIP = ("embed", "safety", "guard", "reward", "parse", "vlm", "vision", "deplot", "fuyu", "clip", "rerank",
        "retriever", "content", "topic", "paligemma", "kosmos", "neva", "vila", "nvclip", "gliner", "translate",
        "riva", "magpie", "audio", "asr", "tts", "diffusion", "whisper", "pii")
TOOLS = [{"type": "function", "function": {
    "name": "list_duct_presets", "description": "Listet Kanaltypen und Standardmaße.",
    "parameters": {"type": "object", "properties": {}}}}]

client = OpenAI(base_url="https://integrate.api.nvidia.com/v1", api_key=os.environ["NVIDIA_API_KEY"], timeout=45, max_retries=0)


def probe(model: str) -> tuple[str, str]:
    t0 = time.time()
    try:
        r = client.chat.completions.create(
            model=model, tools=TOOLS, tool_choice="auto", max_tokens=200, temperature=0.1,
            messages=[{"role": "user", "content": "Welche Kanaltypen gibt es? Nutze das Tool."}])
        m = r.choices[0].message
        kind = "TOOL" if m.tool_calls else "nur Text"
        return model, f"{kind:9s} {time.time() - t0:5.1f}s"
    except Exception as exc:  # noqa: BLE001
        msg = str(exc).replace("\n", " ")
        return model, f"FEHLER    {time.time() - t0:5.1f}s {type(exc).__name__} {msg[:110]}"


if __name__ == "__main__":
    ids = sorted(m.id for m in client.models.list().data)
    ids = [i for i in ids if not any(s in i.lower() for s in SKIP)]
    if len(sys.argv) > 1:
        ids = sys.argv[1:]
    print(f"{len(ids)} Kandidaten", flush=True)
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        for model, res in ex.map(probe, ids):
            print(f"{model:55s} {res}", flush=True)
