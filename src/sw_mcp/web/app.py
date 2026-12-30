"""Web-Backend: MCP-Client (startet sw-mcp per stdio) + NVIDIA-NIM-Agentenschleife, Streaming per SSE.

Der NVIDIA-Key wird nur hier aus der Umgebung (.env) gelesen und nie an den Browser gegeben.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import sys
import tempfile
import threading
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import APITimeoutError, AsyncOpenAI, NotFoundError
from pydantic import BaseModel

try:  # lokale Spracherkennung; schon beim Import laden (native DLLs im Hauptthread)
    from faster_whisper import WhisperModel
except Exception:  # noqa: BLE001 - optional
    WhisperModel = None  # type: ignore[assignment,misc]

ROOT = Path(__file__).resolve().parents[3]
load_dotenv(ROOT / ".env")

NIM_BASE_URL = os.environ.get("NIM_BASE_URL", "https://integrate.api.nvidia.com/v1")
DEFAULT_MODEL = os.environ.get("NIM_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b")  # Lightning = schnellstes, schwächstes der drei
MAX_ROUNDS = int(os.environ.get("MAX_TOOL_ROUNDS", "40"))
OUT_DIR = ROOT / "out"
EXPORT_SUFFIXES = {".step", ".stp", ".stl", ".igs", ".iges", ".x_t", ".pdf", ".dxf", ".png", ".sldprt", ".sldasm", ".slddrw"}

# Die drei Modelle der Oberfläche (Anzeigename ohne Parameterzahl). Am 2026-11-11 mit scripts/probe_nim_catalog.py
# gegen den Account des Nutzers geprüft: erreichbar und mit Tool-Call. Verfügbarkeit kann sich ändern.
# vision: versteht Bilder (am 2026-11-11 getestet: Lightning lehnt Bilder mit HTTP 400 ab, Super und Mistral beschreiben sie).
# no_think: Denkmodus der Nemotron-Modelle aus. Am 2026-11-12 gemessen: Super verbrauchte mit Denken manchmal alle Token
# im Denken (finish=length, leere Antwort) und bündelte mehrere Tool-Aufrufe; ohne Denken 4/4 sofort ein Schritt pro Runde.
MODELS: list[dict[str, Any]] = [
    {"id": "nvidia/nemotron-3.5-lightning-30b-a3b", "label": "NVIDIA Nemotron 3.5 Lightning", "short": "Lightning",
     "note": "Schnell, kein Bildverständnis", "vision": False, "no_think": True},
    {"id": "nvidia/nemotron-3.5-super-vl-120b-a12b", "label": "NVIDIA Nemotron 3.5 Super", "short": "Super",
     "note": "Stärker, versteht Bilder", "vision": True, "no_think": True},
    {"id": "mistralai/mistral-large-4-1t-a52b", "label": "Mistral Large 4", "short": "Mistral",
     "note": "Sehr stark, langsam, versteht Bilder", "vision": True},
]
if DEFAULT_MODEL not in {m["id"] for m in MODELS}:  # per NIM_MODEL gesetztes Sondermodell zusätzlich anbieten
    _name = DEFAULT_MODEL.split("/")[-1]
    MODELS.insert(0, {"id": DEFAULT_MODEL, "label": _name, "short": _name, "note": "", "vision": False})

# Lokale Spracherkennung (Whisper, läuft auf der CPU, kein Audio verlässt den Rechner). Das Modell (small ca. 460 MB)
# wird beim ersten Start einmalig von Hugging Face geladen.
# Am 2026-12-21 auf dem Laptop des Nutzers (i7-1255U, keine GPU) gemessen, 6-s-Satz mit Spracherkennung:
# small ca. 6 s, base ca. 2 s bei gleichem Text (mit fester Sprache Deutsch: small ca. 3,3 s, base ca. 1,1 s). Daher base; WHISPER_MODEL=small für mehr Genauigkeit.
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "base")
WHISPER_PROMPT = ("SolidWorks, Kanaltypen, Leitungsführungskanal, Verdrahtungskanal, Brüstungskanal, Extrusionswerkzeug, "
                  "Düsenplatte, STEP, STL, Blender, Deckel, Mittelsteg, Wandstärke, Millimeter.")
MAX_AUDIO_BYTES = 25 * 1024 * 1024
AUDIO_SUFFIXES = {".webm", ".ogg", ".wav", ".mp3", ".m4a", ".mp4", ".flac"}
_whisper: dict[str, Any] = {"model": None, "error": None, "loading": False}
_whisper_lock = threading.Lock()


def get_whisper() -> Any:
    """Lädt das Whisper-Modell beim ersten Gebrauch (thread-sicher) und gibt es zurück; None bei Fehler."""
    with _whisper_lock:
        if _whisper["model"] is None and _whisper["error"] is None and WhisperModel is not None:
            _whisper["loading"] = True
            try:
                _whisper["model"] = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
            except Exception as exc:  # noqa: BLE001 - Fehlertext an die Oberfläche geben
                _whisper["error"] = f"{type(exc).__name__}: {exc}"
            finally:
                _whisper["loading"] = False
        return _whisper["model"]


UPLOAD_DIR = OUT_DIR / "uploads"
# Quellen für die Konstruktion (werden vom MCP-Server ausgelesen, nicht in SolidWorks geöffnet)
UPLOAD_KINDS = {".png": "image", ".jpg": "image", ".jpeg": "image", ".pdf": "pdf", ".stl": "stl",
                ".step": "step", ".stp": "step", ".blend": "blend"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
MAX_SMALL_BYTES = 25 * 1024 * 1024  # Bilder und PDF

SYSTEM_PROMPT = """\
Du bist ein CAD-Assistent und steuerst über Tools ein echtes SolidWorks 2026 auf dem Rechner des Nutzers.
Ziel: Prototypen für Wand-/Leitungsführungs-, Verdrahtungs- und Brüstungskanäle sowie vereinfachte Extrusionswerkzeuge.
Regeln:
- Alle Maße in Millimetern. Nutze für Kanäle zuerst die fertigen Tools (create_duct, create_end_cap, create_bend,
  derive_extrusion_die); für alles andere die Skizzen-Tools (sketch_begin -> Geometrie -> sketch_end -> extrude_boss/extrude_cut).
- Rufe Tools nacheinander auf und prüfe das Ergebnis (get_bounding_box, get_mass_properties, screenshot), bevor du sagst, dass etwas fertig ist.
- Erfinde keine Tool-Ergebnisse. Wenn ein Tool einen Fehler meldet, erkläre ihn kurz und versuche eine Korrektur.
- Hochgeladene Quellen (Hinweis „[Quelle hochgeladen: …]“) sind VORLAGEN, aus denen du die 3D-Konstruktion in SolidWorks baust.
  Sie werden NICHT in SolidWorks geöffnet. Der Nutzer sagt z. B. „ich brauche die 3D-Konstruktion dazu“: setze das direkt um.
  Vorgehen: analyze_source(name) lesen und mit source_images(name) ansehen. STEP/STL/Blender mit Strangprofil:
  build_from_source(name) und danach Volumen/Maße mit der Quelle vergleichen. Andere 3D-Quellen: source_profile(name, axis,
  position_percent) für Querschnitte holen und mit new_part, sketch_*, extrude_boss/extrude_cut nachbauen (Zylinderflächen
  bei STEP sind Bohrungen). Bild/PDF: beschreibe kurz, was du siehst, übernimm nur lesbare Maße, frage bei fehlenden Maßen nach
  und baue dann das Profil als Polylinie und trage es aus. Blender-Maße sind nur so zuverlässig wie die Szeneneinheit.
- Screenshots zeigt die Oberfläche automatisch an. Füge keine Bilder oder Bild-Links in deine Antwort ein.
- Antworte knapp auf Deutsch. Schreibt der Nutzer in einer anderen Sprache, antworte in seiner Sprache. Exportierte Dateien liegen im Projektordner out/.
"""


class ChatRequest(BaseModel):
    model: str | None = None
    messages: list[dict[str, Any]]
    language: str | None = None  # von Whisper erkannte Sprache der letzten Spracheingabe (ISO-Code, z. B. "fr")


class State:
    session: ClientSession | None = None
    tools: list[dict[str, Any]] = []
    llm: AsyncOpenAI | None = None


state = State()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    key = os.environ.get("NVIDIA_API_KEY", "").strip()
    # Zeitlimit: NIM-Anfragen hängen gelegentlich minutenlang (Standard wären 10 Min.). Nach 60 s abbrechen und bis zu 3-mal neu senden.
    state.llm = (AsyncOpenAI(base_url=NIM_BASE_URL, api_key=key or "missing", timeout=60.0, max_retries=3)
                 if key else None)
    if WhisperModel is not None:  # Modell im Hintergrund vorladen, damit die erste Spracheingabe schnell ist
        threading.Thread(target=get_whisper, name="whisper-warmup", daemon=True).start()
    params = StdioServerParameters(command=sys.executable, args=["-m", "sw_mcp.server"], cwd=str(ROOT))
    async with AsyncExitStack() as stack:
        read, write = await stack.enter_async_context(stdio_client(params))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        listing = await session.list_tools()
        state.session = session
        state.tools = [
            {"type": "function",
             "function": {"name": t.name, "description": t.description or "", "parameters": t.inputSchema}}
            for t in listing.tools
        ]
        yield


app = FastAPI(title="SolidWorks-MCP Web", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


def sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/api/health")
async def health() -> dict:
    return {
        "mcp_tools": len(state.tools), "nim_key": state.llm is not None, "default_model": DEFAULT_MODEL,
        "speech": {"available": WhisperModel is not None, "ready": _whisper["model"] is not None,
                   "loading": _whisper["loading"], "error": _whisper["error"], "model": WHISPER_MODEL},
    }


@app.post("/api/transcribe")
async def transcribe(file: UploadFile = File(...)) -> dict:
    """Wandelt eine Sprachaufnahme (webm/ogg/wav ...) lokal mit Whisper in deutschen Text um."""
    if WhisperModel is None:
        raise HTTPException(503, "Lokale Spracherkennung nicht installiert (Paket faster-whisper).")
    data = await file.read()
    if not data:
        return {"text": "", "language": None}
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Aufnahme zu groß.")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in AUDIO_SUFFIXES:
        suffix = ".webm"

    def work() -> dict[str, Any]:
        model = get_whisper()
        if model is None:
            raise RuntimeError(_whisper["error"] or "Modell nicht verfügbar")
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as fh:
            fh.write(data)
            path = fh.name
        try:
            # Sprache fest Deutsch: die automatische Spracherkennung kostete etwa doppelt so viel Zeit.
            segments, _info = model.transcribe(path, language="de", beam_size=1, vad_filter=True,
                                               condition_on_previous_text=False, initial_prompt=WHISPER_PROMPT)
            text = " ".join(s.text.strip() for s in segments).strip()
            return {"text": text, "language": "de"}
        finally:
            os.unlink(path)

    try:
        return await asyncio.to_thread(work)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"Spracherkennung fehlgeschlagen: {exc}") from exc


@app.get("/api/models")
async def models() -> dict:
    return {"default": DEFAULT_MODEL, "models": MODELS}


@app.get("/api/files/{name}")
async def files(name: str) -> FileResponse:
    path = (OUT_DIR / name).resolve()
    if OUT_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, "Datei nicht gefunden")
    return FileResponse(path)


def safe_upload_path(name: str | None) -> Path | None:
    """Liefert den Pfad einer hochgeladenen Datei, nur wenn der Name ein reiner Dateiname im Upload-Ordner ist."""
    if not name or name != Path(name).name:
        return None
    path = (UPLOAD_DIR / name).resolve()
    if UPLOAD_DIR.resolve() not in path.parents or not path.is_file():
        return None
    return path


def looks_valid(path: Path) -> bool:
    """Grober Inhaltscheck, damit nicht beliebige Dateien mit falscher Endung angenommen werden."""
    suffix = path.suffix.lower()
    with path.open("rb") as fh:
        head = fh.read(64)
    if suffix == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if suffix in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if suffix == ".pdf":
        return b"%PDF-" in head[:1024]
    if suffix in (".step", ".stp"):
        return b"ISO-10303-21" in head
    if suffix == ".stl":
        return head.lstrip()[:5].lower() == b"solid" or path.stat().st_size > 84  # ASCII oder Binär-STL
    if suffix == ".blend":  # unkomprimiert, gzip oder zstd
        return head.startswith(b"BLENDER") or head.startswith(b"\x1f\x8b") or head.startswith(b"\x28\xb5\x2f\xfd")
    return False


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)) -> dict:
    original = Path(file.filename or "").name
    suffix = Path(original).suffix.lower()
    if suffix not in UPLOAD_KINDS:
        raise HTTPException(400, "Unterstützt: Bild (PNG/JPG), PDF, STL, STEP und Blender (.blend).")
    stem = re.sub(r"[^\w.\- ]", "_", Path(original).stem)[:80].strip(" .") or "datei"
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    name, n = f"{stem}{suffix}", 2
    while (UPLOAD_DIR / name).exists():
        name, n = f"{stem}-{n}{suffix}", n + 1
    dest = UPLOAD_DIR / name
    limit = MAX_SMALL_BYTES if UPLOAD_KINDS[suffix] in ("image", "pdf") else MAX_UPLOAD_BYTES
    size = 0
    try:
        with dest.open("wb") as fh:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"Datei zu groß (max. {limit // (1024 * 1024)} MB für {suffix}).")
                fh.write(chunk)
        if not looks_valid(dest):
            raise HTTPException(400, f"Der Inhalt passt nicht zu {suffix}.")
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    return {"name": name, "kind": UPLOAD_KINDS[suffix], "size": size}


@app.get("/api/uploads/{name}")
async def uploaded(name: str) -> FileResponse:
    path = safe_upload_path(name)
    if path is None:
        raise HTTPException(404, "Datei nicht gefunden")
    return FileResponse(path)


@app.get("/api/files")
async def list_files() -> list[dict]:
    if not OUT_DIR.is_dir():
        return []
    items = [p for p in OUT_DIR.iterdir() if is_export_file(p)]
    items.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"name": p.name, "size": p.stat().st_size, "modified": int(p.stat().st_mtime)} for p in items]


def is_export_file(path: Path) -> bool:
    """Ergebnisdateien in out/: keine Ordner, keine temporären SolidWorks-Sperrdateien (~$...) und nur bekannte Endungen."""
    return path.is_file() and not path.name.startswith(("~$", ".")) and path.suffix.lower() in EXPORT_SUFFIXES


@app.delete("/api/files/{name}")
async def delete_file(name: str) -> dict:
    if name != Path(name).name:
        raise HTTPException(400, "Ungültiger Dateiname")
    path = (OUT_DIR / name).resolve()
    if path.parent != OUT_DIR.resolve() or not is_export_file(path):
        raise HTTPException(404, "Datei nicht gefunden")
    try:
        path.unlink()
    except PermissionError as exc:  # z. B. von SolidWorks geöffnet
        raise HTTPException(409, "Die Datei ist gerade in Benutzung (z. B. in SolidWorks geöffnet).") from exc
    return {"deleted": name}


def old_files(days: int) -> list[Path]:
    """Exporte und hochgeladene Vorlagen, die älter als `days` Tage sind."""
    import time

    cutoff = time.time() - days * 86400
    candidates = [p for p in OUT_DIR.iterdir() if is_export_file(p)] if OUT_DIR.is_dir() else []
    if UPLOAD_DIR.is_dir():
        candidates += [p for p in UPLOAD_DIR.iterdir() if p.is_file() and p.suffix.lower() in UPLOAD_KINDS]
    return [p for p in candidates if p.stat().st_mtime < cutoff]


@app.get("/api/cleanup")
async def cleanup_preview(days: int = 30) -> dict:
    """Vorschau: wie viele Dateien (Exporte + Vorlagen) wären älter als `days` Tage?"""
    days = max(1, min(days, 3650))
    files = old_files(days)
    return {"days": days, "count": len(files), "mb": round(sum(p.stat().st_size for p in files) / 1048576, 1)}


@app.post("/api/cleanup")
async def cleanup_run(days: int = 30) -> dict:
    days = max(1, min(days, 3650))
    deleted = failed = 0
    for path in old_files(days):
        try:
            path.unlink()
            deleted += 1
        except OSError:  # in Benutzung: stehen lassen
            failed += 1
    return {"deleted": deleted, "failed": failed}


async def run_tool(name: str, raw_args: str) -> tuple[str, list[str], bool]:
    """Ruft ein MCP-Tool auf. Gibt (Text fürs Modell, Bilder als data-URLs für die UI, Fehlerflag) zurück."""
    assert state.session is not None
    try:
        args = json.loads(raw_args or "{}")
        if not isinstance(args, dict):
            raise ValueError("Argumente müssen ein JSON-Objekt sein")
    except ValueError as exc:
        return f"Ungültige Tool-Argumente: {exc}", [], True
    result = await state.session.call_tool(name, args)
    texts: list[str] = []
    images: list[str] = []
    for c in result.content:
        if c.type == "text":
            texts.append(c.text)
        elif c.type == "image":
            images.append(f"data:{c.mimeType};base64,{c.data}")
            texts.append("[Bild wurde dem Nutzer angezeigt]")
    return "\n".join(texts) or "ok", images, bool(result.isError)


def is_image(name: str) -> bool:
    return name.lower().endswith((".png", ".jpg", ".jpeg"))


def attachment_names(message: dict[str, Any]) -> list[str]:
    return [a.get("name", "") for a in (message.get("attachments") or []) if isinstance(a, dict)]


def build_messages(raw: list[dict[str, Any]], vision: bool) -> list[dict[str, Any]]:
    """Chatverlauf fürs Modell: Anhänge werden als Hinweis (Dateiname) eingefügt, ein PNG der letzten Nachricht als Bild."""
    with_img = [i for i, m in enumerate(raw) if any(is_image(n) for n in attachment_names(m))]
    last_png = with_img[-1] if with_img else -1
    out: list[dict[str, Any]] = []
    for i, m in enumerate(raw):
        role = m.get("role")
        if role not in ("user", "assistant"):
            continue
        notes: list[str] = []
        images: list[dict[str, Any]] = []
        for name in attachment_names(m):
            path = safe_upload_path(name)
            if path is None:
                notes.append(f"[Anhang {name} ist nicht mehr vorhanden]")
            elif is_image(name):
                if i == last_png and vision:
                    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
                    data = base64.b64encode(path.read_bytes()).decode()
                    images.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}})
                    notes.append(f"[Quelle hochgeladen: Bild {name} (oben angehängt). Als Vorlage für die 3D-Konstruktion nutzen.]")
                else:
                    notes.append(f"[Bild {name} wurde früher hochgeladen und wird nicht erneut gesendet; mit source_images ansehen]")
            elif path.suffix.lower() == ".pdf":
                notes.append(f'[Quelle hochgeladen: PDF {name}. Lies analyze_source(name="{name}") und sieh dir die Seiten mit '
                             f'source_images(name="{name}", page=1) an.]')
            else:
                notes.append(f'[Quelle hochgeladen: {UPLOAD_KINDS.get(path.suffix.lower(), "3D")}-Datei {name}. Analysiere sie mit '
                             f'analyze_source(name="{name}"); zum Nachbauen build_from_source oder source_profile.]')
        text = ((m.get("content") or "") + ("\n\n" + "\n".join(notes) if notes else "")).strip()
        if not text and not images:
            continue
        out.append({"role": role, "content": [{"type": "text", "text": text or "Siehe Bild."}, *images] if images else text})
    return out


async def complete(**kwargs: Any) -> AsyncIterator[tuple[str, Any]]:
    """Eine Modellrunde mit Token-Streaming. Liefert ("delta", text) während der Antwort und am Ende
    ("message", (content, tool_calls)). Kann ein Modell kein Streaming mit Tools, wird ohne Streaming wiederholt,
    solange noch nichts ausgegeben wurde."""
    content: list[str] = []
    calls: dict[int, dict[str, str]] = {}
    try:
        stream = await state.llm.chat.completions.create(stream=True, **kwargs)  # type: ignore[union-attr]
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                content.append(delta.content)
                yield "delta", delta.content
            for tc in delta.tool_calls or []:
                slot = calls.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
                if tc.id:
                    slot["id"] = tc.id
                if tc.function and tc.function.name:
                    slot["name"] += tc.function.name
                if tc.function and tc.function.arguments:
                    slot["arguments"] += tc.function.arguments
    except (NotFoundError, APITimeoutError):
        raise
    except Exception:  # noqa: BLE001 - Rückfall auf die Antwort ohne Streaming
        if content or calls:
            raise
        resp = await state.llm.chat.completions.create(**kwargs)  # type: ignore[union-attr]
        msg = resp.choices[0].message
        if msg.content:
            yield "delta", msg.content
        tool_calls = [{"id": tc.id, "name": tc.function.name, "arguments": tc.function.arguments}
                      for tc in msg.tool_calls or []]
        yield "message", (msg.content or "", tool_calls)
        return
    tool_calls = [{"id": c["id"] or f"call_{i}", "name": c["name"], "arguments": c["arguments"]}
                  for i, c in sorted(calls.items()) if c["name"]]
    yield "message", ("".join(content), tool_calls)


async def agent_stream(req: ChatRequest) -> AsyncIterator[str]:
    if state.llm is None:
        yield sse("error", {"message": "NVIDIA_API_KEY fehlt. Eintrag in .env anlegen (siehe .env.example) und Backend neu starten."})
        return
    model = req.model or DEFAULT_MODEL
    vision = any(m["id"] == model and m.get("vision") for m in MODELS)
    extra_body = ({"chat_template_kwargs": {"enable_thinking": False}}
                  if any(m["id"] == model and m.get("no_think") for m in MODELS) else None)
    last_user = next((m for m in reversed(req.messages) if m.get("role") == "user"), {})
    if not vision and any(is_image(n) or n.lower().endswith(".pdf") for n in attachment_names(last_user)):
        yield sse("error", {"message": "Dieses Modell versteht keine Bilder und Zeichnungen. Wähle NVIDIA Nemotron 3.5 Super oder Mistral Large 4."})
        return
    system = SYSTEM_PROMPT
    if req.language and re.fullmatch(r"[a-z]{2,3}", req.language):
        system += (f"\nDer Nutzer hat gerade in der Sprache mit dem ISO-Code \"{req.language}\" gesprochen. "
                   f"Antworte in dieser Sprache; deine Antwort wird vorgelesen, also ohne Tabellen und Aufzählungszeichen.\n")
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
    messages += build_messages(req.messages, vision)
    try:
        for _ in range(MAX_ROUNDS):
            content, tool_calls = "", []
            async for kind, value in complete(
                    model=model, messages=messages, tools=state.tools, tool_choice="auto",
                    temperature=0.2, max_tokens=4096, extra_body=extra_body):
                if kind == "delta":
                    yield sse("text_delta", {"text": value})
                else:
                    content, tool_calls = value
            if content:
                yield sse("text_end", {})
            if not tool_calls:
                if not content:
                    yield sse("error", {"message": f"Modell {model} hat leer geantwortet (kein Text, kein Tool-Aufruf). Bitte ein anderes Modell wählen."})
                else:
                    yield sse("done", {})
                return
            messages.append({
                "role": "assistant", "content": content,
                "tool_calls": [{"id": tc["id"], "type": "function",
                                "function": {"name": tc["name"], "arguments": tc["arguments"]}}
                               for tc in tool_calls],
            })
            round_images: list[str] = []
            for tc in tool_calls:
                yield sse("tool_call", {"id": tc["id"], "name": tc["name"], "arguments": tc["arguments"]})
                text, images, is_error = await run_tool(tc["name"], tc["arguments"])
                yield sse("tool_result", {"id": tc["id"], "text": text, "images": images, "is_error": is_error})
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": text})
                round_images += images
            if vision and round_images:
                # Tool-Nachrichten dürfen keine Bilder tragen: Bilder aus Tool-Ergebnissen (Quellvorschau, Screenshot)
                # kommen als zusätzliche Nutzer-Nachricht, damit ein Bildmodell sie wirklich sieht.
                messages.append({"role": "user", "content": [
                    {"type": "text", "text": "Bild(er) aus dem Ergebnis des letzten Tool-Aufrufs (automatisch angehängt):"},
                    *[{"type": "image_url", "image_url": {"url": url}} for url in round_images[:2]],
                ]})
        yield sse("error", {"message": f"Abbruch nach {MAX_ROUNDS} Tool-Runden."})
    except NotFoundError:
        yield sse("error", {"message": f"Modell {model} ist für diesen NVIDIA-Account nicht verfügbar (404). Bitte ein anderes Modell wählen."})
    except APITimeoutError:
        yield sse("error", {"message": f"Modell {model} hat nicht rechtzeitig geantwortet (Timeout). Anderes Modell wählen oder erneut versuchen."})
    except Exception as exc:  # noqa: BLE001 - dem Nutzer anzeigen statt Stream abzubrechen
        yield sse("error", {"message": f"{type(exc).__name__}: {exc}"})


@app.post("/api/chat")
async def chat(req: ChatRequest) -> StreamingResponse:
    return StreamingResponse(agent_stream(req), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


DIST = ROOT / "web-ui" / "dist"
class RevalidatingStatic(StaticFiles):
    """Immer revalidieren, damit nach einem neuen Build nicht die alte Oberfläche aus dem Browser-Cache kommt."""

    async def get_response(self, path, scope):  # type: ignore[no-untyped-def]
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


if DIST.is_dir():
    app.mount("/", RevalidatingStatic(directory=DIST, html=True), name="ui")


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))


if __name__ == "__main__":
    main()
