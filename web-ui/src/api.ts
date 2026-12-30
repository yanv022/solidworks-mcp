export type Health = { mcp_tools: number; nim_key: boolean; default_model: string };
export type ModelInfo = { id: string; label: string; short: string; note: string; vision: boolean };
export type Models = { default: string; models: ModelInfo[] };
export type FileInfo = { name: string; size: number; modified: number };
export type Attachment = { name: string; kind: "image" | "pdf" | "stl" | "step" | "blend"; size: number };

export type ChatEvent =
  | { event: "text"; data: { text: string } }
  | { event: "text_delta"; data: { text: string } }
  | { event: "text_end"; data: Record<string, never> }
  | { event: "tool_call"; data: { id: string; name: string; arguments: string } }
  | { event: "tool_result"; data: { id: string; text: string; images: string[]; is_error: boolean } }
  | { event: "error"; data: { message: string } }
  | { event: "done"; data: Record<string, never> };

export type ChatMessage = { role: string; content: string; attachments?: { name: string }[] };

export async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
  return res.json() as Promise<T>;
}

/** Lädt eine Datei (PNG, STL, STEP) in den Upload-Ordner des Backends. */
export async function uploadFile(file: File): Promise<Attachment> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/upload", { method: "POST", body: form });
  if (!res.ok) {
    let detail = `Upload fehlgeschlagen (HTTP ${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      /* keine JSON-Antwort */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<Attachment>;
}

/** Liest den SSE-Stream von /api/chat und liefert die Ereignisse nacheinander. */
export async function* streamChat(
  body: { model: string; messages: ChatMessage[]; language?: string },
  signal: AbortSignal,
): AsyncGenerator<ChatEvent> {
  const res = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok || !res.body) throw new Error(`Backend nicht erreichbar (HTTP ${res.status})`);
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      let event = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event: ")) event = line.slice(7);
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      if (data) yield { event, data: JSON.parse(data) } as ChatEvent;
    }
  }
}

/** Schickt eine Sprachaufnahme an das lokale Whisper im Backend und gibt den erkannten Text zurück. */
export async function transcribe(audio: Blob): Promise<{ text: string; language: string | null }> {
  const form = new FormData();
  const ext = audio.type.includes("ogg") ? "ogg" : audio.type.includes("mp4") ? "mp4" : "webm";
  form.append("file", audio, `aufnahme.${ext}`);
  const res = await fetch("/api/transcribe", { method: "POST", body: form });
  if (!res.ok) {
    let detail = `Spracherkennung fehlgeschlagen (HTTP ${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      /* keine JSON-Antwort */
    }
    throw new Error(detail);
  }
  const body = (await res.json()) as { text?: string; language?: string | null };
  return { text: body.text ?? "", language: body.language ?? null };
}

async function errorText(res: Response, fallback: string): Promise<string> {
  try {
    const body = await res.json();
    if (body?.detail) return String(body.detail);
  } catch {
    /* keine JSON-Antwort */
  }
  return fallback;
}

export async function deleteFile(name: string): Promise<void> {
  const res = await fetch(`/api/files/${encodeURIComponent(name)}`, { method: "DELETE" });
  if (!res.ok) throw new Error(await errorText(res, `Löschen fehlgeschlagen (HTTP ${res.status})`));
}

export type CleanupPreview = { days: number; count: number; mb: number };

export async function cleanupPreview(days: number): Promise<CleanupPreview> {
  return getJson<CleanupPreview>(`/api/cleanup?days=${days}`);
}

export async function cleanupRun(days: number): Promise<{ deleted: number; failed: number }> {
  const res = await fetch(`/api/cleanup?days=${days}`, { method: "POST" });
  if (!res.ok) throw new Error(await errorText(res, `Bereinigen fehlgeschlagen (HTTP ${res.status})`));
  return res.json() as Promise<{ deleted: number; failed: number }>;
}
