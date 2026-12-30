import { ReactNode, useCallback, useEffect, useRef, useState } from "react";
import {
  Attachment, CleanupPreview, FileInfo, Health, Models, cleanupPreview, cleanupRun, deleteFile, getJson, streamChat,
  transcribe, uploadFile,
} from "./api";

type Item =
  | { kind: "user"; text: string; attachments?: Attachment[] }
  | { kind: "assistant"; text: string }
  | { kind: "tool"; id: string; name: string; args: string; result?: string; images?: string[]; isError?: boolean }
  | { kind: "error"; text: string };

type IconName =
  | "menu" | "plus" | "send" | "stop" | "file" | "chevron" | "duct" | "slots" | "die" | "parapet"
  | "mic" | "wave" | "check" | "speaker" | "close" | "upload" | "image" | "pdf" | "cube";

const SUGGESTIONS: { title: string; text: string; icon: IconName }[] = [
  {
    title: "Leitungsführungskanal",
    text: "Erzeuge einen Leitungsführungskanal 40×60 mm, 1 m lang, mit Deckel, und exportiere ihn als STEP.",
    icon: "duct",
  },
  {
    title: "Verdrahtungskanal",
    text: "Erstelle einen Verdrahtungskanal mit Seitenschlitzen, 500 mm lang, und zeig mir einen Screenshot.",
    icon: "slots",
  },
  { title: "Brüstungskanal", text: "Baue einen Brüstungskanal mit Mittelsteg, 400 mm lang, mit Deckel.", icon: "parapet" },
  {
    title: "Extrusionswerkzeug",
    text: "Leite aus dem Leitungsführungskanal eine Düsenplatte für das Extrusionswerkzeug ab (2,5 % Aufmaß).",
    icon: "die",
  },
];

const ICON_PATHS: Record<IconName, ReactNode> = {
  menu: <path d="M4 6h16M4 12h16M4 18h16" />,
  plus: <path d="M12 5v14M5 12h14" />,
  send: <path d="M12 19V5M5 12l7-7 7 7" />,
  stop: <rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" stroke="none" />,
  file: <path d="M7 3h7l5 5v13H7zM14 3v5h5" />,
  chevron: <path d="M7 10l5 5 5-5" />,
  duct: <path d="M4 17V8h16v9M4 8l3-3h13M20 8l-3-3" />,
  slots: <path d="M4 7h16v10H4zM8 7v10M12 7v10M16 7v10" />,
  die: <path d="M4 4h16v16H4zM9 15V9h6v6" />,
  parapet: <path d="M4 5h16v14H4zM12 5v14M4 11h16" />,
  mic: <path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM6 11a6 6 0 0 0 12 0M12 17v4" />,
  wave: <path d="M4 10v4M8 7v10M12 4v16M16 7v10M20 10v4" />,
  check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  speaker: <path d="M4 9v6h4l5 4V5L8 9H4zM16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12" />,
  close: <path d="M6 6l12 12M18 6L6 18" />,
  upload: <path d="M12 16V4M7 9l5-5 5 5M5 20h14" />,
  image: <path d="M4 5h16v14H4zM4 16l4.5-4.5 4 4 3-3L20 17M9 9.5h.01" />,
  pdf: <path d="M7 3h7l5 5v13H7zM14 3v5h5M9.5 17v-4h1.6a1.2 1.2 0 0 1 0 2.4H9.5" />,
  cube: <path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3zM12 12l8-4.5M12 12v9M12 12L4 7.5" />,
};

function Icon({ name, size = 22 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {ICON_PATHS[name]}
    </svg>
  );
}

/** Vierzackiger Stern mit Farbverlauf als Assistenten-Symbol; dreht sich, solange gearbeitet wird. */
function Sparkle({ spinning = false, size = 28 }: { spinning?: boolean; size?: number }) {
  return (
    <svg className={spinning ? "sparkle spin" : "sparkle"} width={size} height={size} viewBox="0 0 28 28" aria-hidden="true">
      <defs>
        <linearGradient id="sg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#4285f4" />
          <stop offset="0.55" stopColor="#9b72cb" />
          <stop offset="1" stopColor="#d96570" />
        </linearGradient>
      </defs>
      <path fill="url(#sg)" d="M14 0c.6 7.6 6.4 13.4 14 14-7.6.6-13.4 6.4-14 14-.6-7.6-6.4-13.4-14-14C7.6 13.4 13.4 7.6 14 0z" />
    </svg>
  );
}

function prettyArgs(raw: string): string {
  try {
    return JSON.stringify(JSON.parse(raw || "{}"), null, 2);
  } catch {
    return raw;
  }
}

/** Minimales Inline-Markdown: **fett** und `code`; erfundene Bild-Links des Modells werden ausgeblendet. */
function renderInline(text: string) {
  return text.split(/(!\[[^\]]*\]\([^)]+\)|\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
    if (/^!\[[^\]]*\]\([^)]+\)$/.test(part)) return null;
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <strong key={i}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) return <code key={i}>{part.slice(1, -1)}</code>;
    return part;
  });
}

function tableCells(line: string): string[] {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
}

/** Inline-Markdown plus einfache Tabellen (| a | b | mit Trennzeile), wie sie die Modelle gern schreiben. */
function renderMarkdown(text: string) {
  const lines = text.split("\n");
  const out: ReactNode[] = [];
  let buf: string[] = [];
  let key = 0;
  const flush = () => {
    if (buf.length) {
      out.push(<span key={key++}>{renderInline(buf.join("\n"))}</span>);
      buf = [];
    }
  };
  for (let i = 0; i < lines.length; ) {
    if (lines[i].trim().startsWith("|") && i + 1 < lines.length && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
      flush();
      const header = tableCells(lines[i]);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(tableCells(lines[i++]));
      out.push(
        <div className="table-wrap" key={key++}>
          <table>
            <thead><tr>{header.map((h, j) => <th key={j}>{renderInline(h)}</th>)}</tr></thead>
            <tbody>{rows.map((r, ri) => <tr key={ri}>{r.map((c, ci) => <td key={ci}>{renderInline(c)}</td>)}</tr>)}</tbody>
          </table>
        </div>,
      );
    } else {
      buf.push(lines[i++]);
    }
  }
  flush();
  return out;
}

function ToolCard({ item }: { item: Extract<Item, { kind: "tool" }> }) {
  const pending = item.result === undefined;
  const state = pending ? "pending" : item.isError ? "err" : "ok";
  return (
    <details className={`step ${state}`} open={item.isError}>
      <summary>
        <span className="dot" />
        <span className="step-name">{item.name}</span>
        <span className="step-state">{pending ? "läuft …" : item.isError ? "Fehler" : "fertig"}</span>
        <Icon name="chevron" size={18} />
      </summary>
      <pre>{prettyArgs(item.args)}</pre>
      {item.result && <pre>{item.result}</pre>}
      {item.images?.map((src, i) => <img key={i} className="shot" src={src} alt="Bild" />)}
    </details>
  );
}

const KIND_ICON: Record<Attachment["kind"], IconName> = { image: "image", pdf: "pdf", stl: "cube", step: "cube", blend: "cube" };
const KIND_LABEL: Record<Attachment["kind"], string> = { image: "Bild", pdf: "PDF", stl: "STL", step: "STEP", blend: "Blender" };

function AttachmentChip({ att, onRemove }: { att: Attachment; onRemove?: () => void }) {
  return (
    <span className={`chip-att ${att.kind}`} title={att.name}>
      {att.kind === "image" ? (
        <img src={`/api/uploads/${encodeURIComponent(att.name)}`} alt="" />
      ) : (
        <span className="chip-icon"><Icon name={KIND_ICON[att.kind]} size={20} /></span>
      )}
      <span className="chip-text">
        <span className="chip-name">{att.name}</span>
        <span className="chip-kind">{KIND_LABEL[att.kind]}</span>
      </span>
      {onRemove && (
        <button type="button" className="chip-x" onClick={onRemove} aria-label={`${att.name} entfernen`}>
          <Icon name="close" size={14} />
        </button>
      )}
    </span>
  );
}

// ---------------------------------------------------------------- Sprache (Deutsch): Aufnahme + lokales Whisper im Backend

const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;

function plainText(text: string): string {
  const spoken = text.split("\n").filter((l) => !l.trim().startsWith("|")).join(" "); // Tabellen nicht vorlesen
  return spoken.replace(/!\[[^\]]*\]\([^)]*\)/g, "").replace(/[*`#>|_]/g, "").replace(/\s+/g, " ").trim();
}

/**
 * Liest eine Antwort vor, während sie noch gestreamt wird: Text kommt stückweise per feed(), jeder fertige Satz
 * wird sofort in die Sprachausgabe gegeben. Kurze Sätze einzeln vorlesen umgeht auch Chromes Abbruch nach ~15 s.
 */
class StreamSpeaker {
  private buf = "";
  private pending = 0;
  private gen = 0;
  private idleWaiters: (() => void)[] = [];
  /** Sprache der Ausgabe (BCP-47, z. B. "fr-FR"); wählt die passende Stimme. */
  lang = "de-DE";
  onSpeaking: (speaking: boolean) => void = () => undefined;

  get speaking(): boolean {
    return this.pending > 0;
  }

  feed(chunk: string) {
    this.buf += chunk;
    // Satzende: . ! ? : ; gefolgt von Leerraum, oder Zeilenumbruch. Zahlen wie "2.5" bleiben zusammen.
    const re = /([.!?;:](?=\s)|\n)/g;
    let cut = -1;
    let m: RegExpExecArray | null;
    while ((m = re.exec(this.buf))) {
      if (m.index + 1 >= 12 || m[0] === "\n") cut = m.index; // sehr kurze Stücke ("Ok.") mit dem nächsten Satz lesen
    }
    if (cut >= 0) {
      const sentence = this.buf.slice(0, cut + 1);
      this.buf = this.buf.slice(cut + 1);
      this.say(sentence);
    }
  }

  /** Rest ausgeben (Ende einer Nachricht). */
  flush() {
    const rest = this.buf;
    this.buf = "";
    this.say(rest);
    this.checkIdle();
  }

  cancel() {
    this.gen += 1;
    this.buf = "";
    this.pending = 0;
    if (canSpeak) window.speechSynthesis.cancel();
    this.onSpeaking(false);
    this.checkIdle();
  }

  /** cb läuft, sobald nichts mehr vorgelesen wird (sofort, wenn gerade still). */
  whenIdle(cb: () => void) {
    this.idleWaiters.push(cb);
    this.checkIdle();
  }

  private checkIdle() {
    if (this.pending > 0 || this.buf.trim()) return;
    const waiters = this.idleWaiters;
    this.idleWaiters = [];
    waiters.forEach((w) => w());
  }

  private say(text: string) {
    const lines = text.split("\n").filter((l) => !l.trim().startsWith("|")); // Tabellen nicht vorlesen
    const clean = plainText(lines.join(" "));
    if (!canSpeak || !/[\p{L}\p{N}]/u.test(clean)) return;
    try {
      const synth = window.speechSynthesis;
      const utter = new SpeechSynthesisUtterance(clean);
      utter.lang = this.lang;
      utter.rate = 1.05;
      const base = this.lang.slice(0, 2).toLowerCase();
      const voices = synth.getVoices().filter((v) => v.lang.toLowerCase().replace("_", "-").startsWith(base));
      const voice = voices.find((v) => /natural|online/i.test(v.name)) ?? voices[0]; // natürliche Stimmen bevorzugen
      if (voice) utter.voice = voice;
      const gen = this.gen;
      let done = false;
      const finish = () => {
        if (done || gen !== this.gen) return;
        done = true;
        this.pending -= 1;
        if (this.pending === 0) this.onSpeaking(false);
        this.checkIdle();
      };
      utter.onend = finish;
      utter.onerror = finish;
      this.pending += 1;
      if (this.pending === 1) this.onSpeaking(true);
      synth.speak(utter);
    } catch {
      /* Sprachausgabe ist optional: nie die App dafür abstürzen lassen */
    }
  }
}

const speaker = new StreamSpeaker();

const LOCALES: Record<string, string> = { de: "de-DE", fr: "fr-FR", en: "en-US", it: "it-IT", es: "es-ES", pt: "pt-PT", nl: "nl-NL" };

/** Grobe Spracherkennung für getippten Text (Wörter zählen), damit das Vorlesen die richtige Stimme nimmt. */
function guessLang(text: string): string | null {
  const words = text.toLowerCase().match(/[\p{L}']+/gu) ?? [];
  const lists: Record<string, string[]> = {
    fr: ["le", "la", "les", "des", "est", "et", "un", "une", "je", "tu", "pour", "avec", "pas", "que", "du", "fais", "crée"],
    de: ["der", "die", "das", "und", "ist", "ein", "eine", "ich", "mit", "nicht", "für", "zu", "den", "erstelle", "baue"],
    en: ["the", "and", "is", "a", "an", "i", "you", "with", "for", "to", "of", "make", "create", "build"],
    it: ["il", "lo", "gli", "e", "è", "di", "che", "per", "con", "una", "crea"],
    es: ["el", "los", "las", "y", "es", "de", "que", "para", "con", "una"],
  };
  let best: string | null = null;
  let bestN = 0;
  for (const [lang, list] of Object.entries(lists)) {
    const n = words.filter((w) => list.includes(w)).length;
    if (n > bestN) [best, bestN] = [lang, n];
  }
  return best;
}

function localeFor(lang: string | null | undefined): string {
  return (lang && LOCALES[lang]) || lang || "de-DE";
}

function micError(err: unknown): string {
  const name = err instanceof Error ? err.name : "";
  if (name === "NotAllowedError" || name === "SecurityError")
    return "Mikrofon-Zugriff blockiert. Erlaube das Mikrofon für diese Seite (bzw. in den Windows-Datenschutzeinstellungen).";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "Kein Mikrofon gefunden.";
  if (name === "NotReadableError") return "Das Mikrofon wird gerade von einem anderen Programm benutzt.";
  return err instanceof Error ? err.message : String(err);
}

type RecCtl = { stop: () => void; abort: () => void };

function pickMime(): string | undefined {
  for (const m of ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"]) {
    if (MediaRecorder.isTypeSupported(m)) return m;
  }
  return undefined;
}

/**
 * Nimmt eine Äußerung auf und beendet sie selbst nach einer Sprechpause. Gibt null zurück, wenn nichts gesprochen wurde.
 * ctl.stop() beendet manuell (Aufnahme wird behalten), ctl.abort() verwirft sie.
 */
async function recordUtterance(opts: { maxMs: number; silenceMs: number; noSpeechMs: number }, ctl: RecCtl): Promise<Blob | null> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const AC: typeof AudioContext = window.AudioContext || (window as any).webkitAudioContext;
  const ctx = new AC();
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  ctx.createMediaStreamSource(stream).connect(analyser);
  const mime = pickMime();
  const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  const chunks: Blob[] = [];
  rec.ondataavailable = (e) => {
    if (e.data.size) chunks.push(e.data);
  };
  const samples = new Float32Array(analyser.fftSize);
  const t0 = performance.now();
  let spoke = false;
  let lastVoice = t0;
  let noise = 0;
  let noiseN = 0;
  return new Promise<Blob | null>((resolve) => {
    let timer = 0;
    let keep = true;
    let finished = false;
    const done = () => {
      stream.getTracks().forEach((t) => t.stop());
      void ctx.close();
      resolve(keep && spoke ? new Blob(chunks, { type: rec.mimeType || "audio/webm" }) : null);
    };
    const finish = (k: boolean) => {
      if (finished) return;
      finished = true;
      keep = k;
      window.clearInterval(timer);
      if (rec.state !== "inactive") rec.stop();
      else done();
    };
    rec.onstop = done;
    ctl.stop = () => {
      spoke = true; // manuell beendet: immer auswerten (Whisper filtert Stille selbst)
      finish(true);
    };
    ctl.abort = () => finish(false);
    rec.start(250);
    timer = window.setInterval(() => {
      analyser.getFloatTimeDomainData(samples);
      let sum = 0;
      for (const v of samples) sum += v * v;
      const rms = Math.sqrt(sum / samples.length);
      const now = performance.now();
      if (now - t0 < 400) {
        noise += rms; // in den ersten 400 ms den Rauschpegel messen
        noiseN += 1;
        return;
      }
      const threshold = Math.max(0.02, (noiseN ? noise / noiseN : 0) * 3);
      if (rms > threshold) {
        spoke = true;
        lastVoice = now;
      }
      if (spoke && now - lastVoice > opts.silenceMs) finish(true);
      else if (!spoke && now - t0 > opts.noSpeechMs) finish(false);
      else if (now - t0 > opts.maxMs) finish(true);
    }, 100);
  });
}

function readSidebarPref(): boolean {
  if (window.innerWidth < 900) return false; // schmale Fenster: Seitenleiste ist ein Drawer und startet zu
  try {
    const v = localStorage.getItem("sidebar-open");
    if (v !== null) return v === "1";
  } catch {
    /* localStorage nicht verfügbar */
  }
  return window.innerWidth >= 900;
}

// ---------------------------------------------------------------- Exporte (Seitenleiste)

const PREVIEW_COUNT = 6;

function ago(sec: number): string {
  const d = Math.max(0, Date.now() / 1000 - sec);
  if (d < 90) return "gerade eben";
  if (d < 3600) return `vor ${Math.round(d / 60)} Min.`;
  if (d < 86400) return `vor ${Math.round(d / 3600)} Std.`;
  const days = Math.round(d / 86400);
  if (days === 1) return "gestern";
  if (days < 30) return `vor ${days} Tagen`;
  return new Date(sec * 1000).toLocaleDateString("de-DE");
}

function fmtSize(bytes: number): string {
  return bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} kB`;
}

/** Liste der Ergebnisdateien: neueste zuerst, Suche, Löschen mit Rückfrage und Bereinigen alter Dateien mit Vorschau. */
function ExportsPanel({ files, onChanged }: { files: FileInfo[]; onChanged: () => void }) {
  const [query, setQuery] = useState("");
  const [all, setAll] = useState(false);
  const [confirm, setConfirm] = useState<string | null>(null);
  const [cleanOpen, setCleanOpen] = useState(false);
  const [days, setDays] = useState<number | null>(null);
  const [preview, setPreview] = useState<CleanupPreview | null>(null);
  const [msg, setMsg] = useState("");

  const q = query.trim().toLowerCase();
  const filtered = q ? files.filter((f) => f.name.toLowerCase().includes(q)) : files;
  const visible = all || q ? filtered : filtered.slice(0, PREVIEW_COUNT);

  const remove = async (name: string) => {
    try {
      await deleteFile(name);
      setMsg("");
    } catch (err) {
      setMsg(err instanceof Error ? err.message : String(err));
    }
    setConfirm(null);
    onChanged();
  };

  const pickDays = (d: number) => {
    setDays(d);
    setPreview(null);
    setMsg("");
    cleanupPreview(d).then(setPreview).catch((err) => setMsg(err instanceof Error ? err.message : String(err)));
  };

  const runCleanup = async () => {
    if (days === null) return;
    try {
      const r = await cleanupRun(days);
      setMsg(`${r.deleted} Dateien gelöscht${r.failed ? `, ${r.failed} in Benutzung (übersprungen)` : ""}.`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : String(err));
    }
    setCleanOpen(false);
    setDays(null);
    setPreview(null);
    onChanged();
  };

  return (
    <div className="side-section label">
      <div className="side-head">
        <h2>
          Exporte <span className="count">{files.length}</span>
        </h2>
        {files.length > 0 && (
          <button
            type="button"
            className="link-btn"
            onClick={() => {
              setCleanOpen((o) => !o);
              setDays(null);
              setPreview(null);
              setMsg("");
            }}
          >
            Bereinigen
          </button>
        )}
      </div>

      {cleanOpen && (
        <div className="cleanup">
          <p>Dateien löschen, die älter sind als:</p>
          <div className="row">
            {[7, 30, 90].map((d) => (
              <button key={d} type="button" className={days === d ? "on" : ""} onClick={() => pickDays(d)}>
                {d} Tage
              </button>
            ))}
          </div>
          {days !== null &&
            (preview === null ? (
              <p className="muted">Prüfe …</p>
            ) : preview.count === 0 ? (
              <p className="muted">Nichts zu löschen.</p>
            ) : (
              <>
                <p>
                  {preview.count} Dateien ({preview.mb} MB) einschließlich hochgeladener Vorlagen werden gelöscht. Das lässt sich
                  nicht rückgängig machen.
                </p>
                <div className="row">
                  <button type="button" className="danger" onClick={runCleanup}>Löschen</button>
                  <button type="button" onClick={() => setCleanOpen(false)}>Abbrechen</button>
                </div>
              </>
            ))}
        </div>
      )}
      {msg && <p className="muted">{msg}</p>}

      {files.length > PREVIEW_COUNT && (
        <input className="search" type="search" placeholder="Dateien suchen …" value={query} onChange={(e) => setQuery(e.target.value)} />
      )}
      {files.length === 0 && <p className="muted">Noch keine Dateien.</p>}
      {files.length > 0 && filtered.length === 0 && <p className="muted">Keine Treffer.</p>}

      <ul>
        {visible.map((f) => (
          <li key={f.name} className={confirm === f.name ? "confirming" : ""}>
            {confirm === f.name ? (
              <div className="confirm">
                <span>„{f.name}“ löschen?</span>
                <div className="row">
                  <button type="button" className="danger" onClick={() => void remove(f.name)}>Löschen</button>
                  <button type="button" onClick={() => setConfirm(null)}>Abbrechen</button>
                </div>
              </div>
            ) : (
              <>
                <a href={`/api/files/${encodeURIComponent(f.name)}`} download title={f.name}>
                  <Icon name="file" size={18} />
                  <span className="fmeta">
                    <span className="fname">{f.name}</span>
                    <span className="fsub">{fmtSize(f.size)} · {ago(f.modified)}</span>
                  </span>
                </a>
                <button type="button" className="del" aria-label={`${f.name} löschen`} title="Löschen" onClick={() => setConfirm(f.name)}>
                  <Icon name="close" size={14} />
                </button>
              </>
            )}
          </li>
        ))}
      </ul>
      {!q && filtered.length > PREVIEW_COUNT && (
        <button type="button" className="link-btn more" onClick={() => setAll((a) => !a)}>
          {all ? "Weniger anzeigen" : `Alle anzeigen (${filtered.length})`}
        </button>
      )}
    </div>
  );
}

const ACCEPT = ".png,.jpg,.jpeg,.pdf,.stl,.step,.stp,.blend";

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState(false);
  const [models, setModels] = useState<Models | null>(null);
  const [model, setModel] = useState("");
  const [files, setFiles] = useState<FileInfo[]>([]);
  const [items, setItems] = useState<Item[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [sidebar, setSidebar] = useState(readSidebarPref);
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [uploading, setUploading] = useState(false);
  const [menu, setMenu] = useState<null | "plus" | "model">(null);
  const [notice, setNotice] = useState("");
  const [speakOut, setSpeakOut] = useState(false);
  const [voiceMode, setVoiceMode] = useState(false);
  const [listening, setListening] = useState(false);
  const [phase, setPhase] = useState<"listening" | "transcribing" | "thinking" | "speaking">("listening");
  const [transcribing, setTranscribing] = useState(false);
  const [dragging, setDragging] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);
  const taRef = useRef<HTMLTextAreaElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const composerRef = useRef<HTMLDivElement | null>(null);
  // Spiegel des Zustands für Callbacks der Sprachsteuerung (laufen außerhalb des Renderzyklus)
  const itemsRef = useRef<Item[]>([]);
  const inputRef = useRef("");
  const attsRef = useRef<Attachment[]>([]);
  const modelRef = useRef("");
  const modelsRef = useRef<Models | null>(null);
  const busyRef = useRef(false);
  const voiceRef = useRef(false);
  const speakRef = useRef(false);
  const langRef = useRef<string | null>(null); // von Whisper erkannte Sprache der letzten Spracheingabe
  const dictatedRef = useRef(false); // Eingabefeld enthält diktierten Text
  const muteRef = useRef(false); // Rest der laufenden Antwort nicht mehr vorlesen (nach "Unterbrechen")
  const recCtlRef = useRef<RecCtl | null>(null);
  const noSpeechRef = useRef(0);
  const wasBusy = useRef(false);
  const sendRef = useRef<((text: string, viaVoice?: boolean) => Promise<void>) | undefined>(undefined);

  itemsRef.current = items;
  inputRef.current = input;
  attsRef.current = attachments;
  modelRef.current = model;
  modelsRef.current = models;
  busyRef.current = busy;
  speakRef.current = speakOut;

  const refreshFiles = useCallback(() => {
    getJson<FileInfo[]>("/api/files").then(setFiles).catch(() => undefined);
  }, []);

  useEffect(() => {
    getJson<Health>("/api/health").then(setHealth).catch(() => setHealthError(true));
    getJson<Models>("/api/models")
      .then((m) => {
        setModels(m);
        setModel(m.default);
      })
      .catch(() => undefined);
    refreshFiles();
  }, [refreshFiles]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [items]);

  useEffect(() => {
    if (window.innerWidth < 900) return; // Drawer-Zustand auf dem Handy nicht als Desktop-Einstellung merken
    try {
      localStorage.setItem("sidebar-open", sidebar ? "1" : "0");
    } catch {
      /* ignorieren */
    }
  }, [sidebar]);

  useEffect(() => {
    const ta = taRef.current;
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = `${Math.min(ta.scrollHeight, 200)}px`;
  }, [input]);

  // Menüs schließen: Klick außerhalb oder Escape
  useEffect(() => {
    if (!menu) return;
    const onDown = (e: MouseEvent) => {
      if (composerRef.current && !composerRef.current.contains(e.target as Node)) setMenu(null);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMenu(null);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [menu]);

  // ---------------------------------------------------------------- Sprachsteuerung

  const stopVoice = useCallback(() => {
    voiceRef.current = false;
    setVoiceMode(false);
    setListening(false);
    setTranscribing(false);
    recCtlRef.current?.abort();
    recCtlRef.current = null;
    speaker.cancel();
  }, []);

  const startListening = useCallback(
    async (auto: boolean): Promise<void> => {
      if (recCtlRef.current) return; // nimmt schon auf
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
        setNotice("Dieser Browser kann keine Sprache aufnehmen.");
        if (auto) stopVoice();
        return;
      }
      speaker.cancel();
      const ctl: RecCtl = { stop: () => undefined, abort: () => undefined };
      recCtlRef.current = ctl;
      setListening(true);
      if (auto) setPhase("listening");
      const noSpeech = () => {
        noSpeechRef.current += 1;
        if (noSpeechRef.current >= 3) {
          setNotice("Nichts gehört. Sprachmodus beendet.");
          stopVoice();
        } else {
          void startListening(true);
        }
      };
      let blob: Blob | null;
      try {
        blob = await recordUtterance(
          auto ? { maxMs: 30000, silenceMs: 1000, noSpeechMs: 9000 } : { maxMs: 60000, silenceMs: 2500, noSpeechMs: 12000 },
          ctl,
        );
      } catch (err) {
        recCtlRef.current = null;
        setListening(false);
        setNotice(micError(err));
        if (auto) stopVoice();
        return;
      }
      recCtlRef.current = null;
      setListening(false);
      if (auto && !voiceRef.current) return; // Sprachmodus wurde inzwischen beendet
      if (!blob) {
        if (auto) noSpeech();
        return;
      }
      setTranscribing(true);
      if (auto) setPhase("transcribing");
      const slow = window.setTimeout(
        () => setNotice("Die Erkennung dauert beim ersten Mal länger, weil das Sprachmodell geladen wird (einmalig)."),
        9000,
      );
      let text = "";
      try {
        const res = await transcribe(blob);
        text = res.text.trim();
        langRef.current = res.language;
      } catch (err) {
        setNotice(err instanceof Error ? err.message : String(err));
        if (auto) stopVoice();
        return;
      } finally {
        window.clearTimeout(slow);
        setTranscribing(false);
      }
      if (auto) {
        if (!voiceRef.current) return;
        if (text) {
          noSpeechRef.current = 0;
          setNotice("");
          void sendRef.current?.(text, true);
        } else {
          noSpeech();
        }
      } else if (text) {
        setNotice("");
        dictatedRef.current = true;
        setInput((prev) => (prev ? `${prev.trimEnd()} ${text}` : text));
        taRef.current?.focus();
      }
    },
    [stopVoice],
  );

  const toggleVoice = () => {
    if (voiceRef.current) {
      stopVoice();
      return;
    }
    setNotice("");
    voiceRef.current = true;
    noSpeechRef.current = 0;
    setVoiceMode(true);
    void startListening(true);
  };

  const toggleDictation = () => {
    if (voiceRef.current || transcribing) return;
    if (listening) {
      recCtlRef.current?.stop();
      return;
    }
    setNotice("");
    void startListening(false);
  };

  // Die Antwort wird schon während des Streamings vorgelesen (siehe send). Anzeige: "Spreche" solange Ton läuft.
  useEffect(() => {
    speaker.onSpeaking = (on) => {
      if (!voiceRef.current) return;
      if (on) setPhase("speaking");
      else if (busyRef.current) setPhase("thinking");
    };
    return () => {
      speaker.onSpeaking = () => undefined;
    };
  }, []);

  // Nach jeder Antwort: im Sprachmodus wieder zuhören, sobald zu Ende vorgelesen ist
  useEffect(() => {
    if (busy) {
      wasBusy.current = true;
      if (voiceRef.current && !speaker.speaking) setPhase("thinking");
      return;
    }
    if (!wasBusy.current) return;
    wasBusy.current = false;
    if (!voiceRef.current) return;
    const last = itemsRef.current[itemsRef.current.length - 1];
    if (last?.kind === "error") {
      stopVoice();
      return;
    }
    speaker.whenIdle(() => {
      if (voiceRef.current && !busyRef.current) void startListening(true);
    });
  }, [busy, startListening, stopVoice]);

  /**
   * Ins Wort fallen: Vorlesen abbrechen. Ist die Antwort fertig, wird sofort wieder zugehört. Arbeitet das Modell noch
   * an SolidWorks, läuft das weiter (kein halb gebautes Teil), nur der Rest dieser Antwort wird nicht mehr vorgelesen.
   */
  const interrupt = () => {
    if (!voiceRef.current) return;
    speaker.cancel();
    if (busyRef.current) {
      muteRef.current = true;
      setPhase("thinking");
    } else {
      void startListening(true);
    }
  };

  useEffect(() => () => stopVoice(), [stopVoice]);

  // ---------------------------------------------------------------- Dateien

  /** Bilder und Zeichnungen versteht nur ein Vision-Modell: bei Bedarf automatisch umschalten. */
  const ensureVision = useCallback(() => {
    const list = modelsRef.current?.models;
    const current = list?.find((m) => m.id === modelRef.current);
    if (!list || !current || current.vision) return modelRef.current;
    const vision = list.find((m) => m.vision);
    if (!vision) return modelRef.current;
    setModel(vision.id);
    modelRef.current = vision.id;
    setNotice(`Zu „${vision.label}“ gewechselt: Nur dieses Modell versteht Bilder und Zeichnungen.`);
    return vision.id;
  }, []);

  const handleFiles = useCallback(
    async (list: File[] | FileList) => {
      const arr = Array.from(list);
      if (!arr.length) return;
      setUploading(true);
      setNotice("");
      setMenu(null);
      try {
        for (const f of arr) {
          const att = await uploadFile(f);
          setAttachments((cur) => [...cur, att]);
          if (att.kind === "image" || att.kind === "pdf") ensureVision();
        }
      } catch (err) {
        setNotice(err instanceof Error ? err.message : String(err));
      } finally {
        setUploading(false);
        if (fileRef.current) fileRef.current.value = "";
      }
    },
    [ensureVision],
  );

  // ---------------------------------------------------------------- Senden

  const send = useCallback(
    async (text: string, viaVoice = false) => {
      const prompt = text.trim();
      const spoken = viaVoice || dictatedRef.current;
      const atts = attsRef.current;
      if ((!prompt && atts.length === 0) || busyRef.current) return;
      const needsVision = atts.some((a) => a.kind === "image" || a.kind === "pdf");
      const modelId = needsVision ? ensureVision() : modelRef.current;
      const userItem: Item = { kind: "user", text: prompt, attachments: atts.length ? atts : undefined };
      const history = [...itemsRef.current, userItem];
      itemsRef.current = history;
      setItems(history);
      setInput("");
      setAttachments([]);
      setMenu(null);
      busyRef.current = true;
      setBusy(true);
      if (window.innerWidth < 900) setSidebar(false);
      const controller = new AbortController();
      abortRef.current = controller;
      const messages = history
        .filter((i): i is Extract<Item, { kind: "user" | "assistant" }> => i.kind === "user" || i.kind === "assistant")
        .map((i) => ({
          role: i.kind,
          content: i.text,
          attachments: i.kind === "user" && i.attachments ? i.attachments.map((a) => ({ name: a.name })) : undefined,
        }));
      muteRef.current = false;
      dictatedRef.current = false;
      speaker.cancel();
      // Antwortsprache: gesprochen -> von Whisper erkannt; getippt -> aus dem Text geschätzt
      const spokenLang = spoken ? (langRef.current ?? undefined) : undefined;
      speaker.lang = localeFor(spokenLang ?? guessLang(prompt) ?? langRef.current);
      const speak = () => (voiceRef.current || speakRef.current) && !muteRef.current;
      let open = false; // eine Assistenten-Nachricht wird gerade gestreamt
      const endText = () => {
        if (open && speak()) speaker.flush();
        open = false;
      };
      try {
        for await (const ev of streamChat({ model: modelId, messages, language: spokenLang }, controller.signal)) {
          if (ev.event === "text_delta") {
            const chunk = ev.data.text;
            const wasOpen = open;
            open = true;
            setItems((cur) => {
              const last = cur[cur.length - 1];
              if (wasOpen && last?.kind === "assistant") return [...cur.slice(0, -1), { ...last, text: last.text + chunk }];
              return [...cur, { kind: "assistant", text: chunk }];
            });
            if (speak()) speaker.feed(chunk);
          } else if (ev.event === "text_end") {
            endText();
          } else if (ev.event === "text") {
            endText();
            setItems((cur) => [...cur, { kind: "assistant", text: ev.data.text }]);
            if (speak()) {
              speaker.feed(ev.data.text);
              speaker.flush();
            }
          } else if (ev.event === "tool_call") {
            endText();
            setItems((cur) => [...cur, { kind: "tool", id: ev.data.id, name: ev.data.name, args: ev.data.arguments }]);
          } else if (ev.event === "tool_result") {
            setItems((cur) =>
              cur.map((i) =>
                i.kind === "tool" && i.id === ev.data.id
                  ? { ...i, result: ev.data.text, images: ev.data.images, isError: ev.data.is_error }
                  : i,
              ),
            );
            refreshFiles();
          } else if (ev.event === "error") {
            setItems((cur) => [...cur, { kind: "error", text: ev.data.message }]);
          }
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setItems((cur) => [...cur, { kind: "error", text: err instanceof Error ? err.message : String(err) }]);
        }
      } finally {
        endText();
        if (controller.signal.aborted) speaker.cancel();
        setBusy(false);
        busyRef.current = false;
        abortRef.current = null;
      }
    },
    [ensureVision, refreshFiles],
  );
  sendRef.current = send;

  const newChat = () => {
    abortRef.current?.abort();
    stopVoice();
    setItems([]);
    setInput("");
    setAttachments([]);
    setNotice("");
    taRef.current?.focus();
  };

  const status = healthError
    ? { text: "Backend nicht erreichbar", warn: true }
    : health
      ? health.nim_key
        ? { text: `${health.mcp_tools} Tools verbunden`, warn: false }
        : { text: "NVIDIA_API_KEY fehlt", warn: true }
      : { text: "verbinde …", warn: false };

  const empty = items.length === 0;
  const current = models?.models.find((m) => m.id === model);
  const canSend = input.trim().length > 0 || attachments.length > 0;

  return (
    <div
      className={`shell ${sidebar ? "sidebar-open" : ""}`}
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes("Files")) {
          e.preventDefault();
          setDragging(true);
        }
      }}
      onDragLeave={(e) => {
        if (e.currentTarget === e.target) setDragging(false);
      }}
      onDrop={(e) => {
        if (e.dataTransfer.files.length) {
          e.preventDefault();
          setDragging(false);
          void handleFiles(e.dataTransfer.files);
        }
      }}
    >
      <div className="scrim" onClick={() => setSidebar(false)} />

      <aside className="sidebar">
        <div className="sidebar-top">
          <button className="icon-btn" onClick={() => setSidebar((s) => !s)} aria-label="Seitenleiste ein-/ausklappen">
            <Icon name="menu" />
          </button>
        </div>
        <button className="new-chat" onClick={newChat} title="Neuer Chat">
          <Icon name="plus" size={20} />
          <span className="label">Neuer Chat</span>
        </button>
        <ExportsPanel files={files} onChanged={refreshFiles} />
      </aside>

      <div className="main">
        <header className="topbar">
          <button className="icon-btn menu-mobile" onClick={() => setSidebar(true)} aria-label="Menü öffnen">
            <Icon name="menu" />
          </button>
          <span className="brand">SolidWorks-Assistent</span>
          <span className={`status ${status.warn ? "warn" : ""}`}>
            <i />
            <span>{status.text}</span>
          </span>
        </header>

        <div className="scroll">
          <div className="column">
            {empty ? (
              <section className="hero">
                <h1>
                  <span className="gradient">Hallo!</span>
                </h1>
                <p className="hero-sub">Was soll SolidWorks heute bauen?</p>
                <div className="cards">
                  {SUGGESTIONS.map((s) => (
                    <button key={s.title} className="card" onClick={() => send(s.text)} disabled={busy}>
                      <span className="card-title">{s.title}</span>
                      <span className="card-text">{s.text}</span>
                      <span className="card-icon"><Icon name={s.icon} size={20} /></span>
                    </button>
                  ))}
                </div>
                <p className="hero-hint">
                  Oder lade eine Vorlage hoch (Bild, PDF, STL, STEP oder Blender) und sag, was daraus gebaut werden soll.
                </p>
              </section>
            ) : (
              <div className="thread">
                {items.map((item, i) => {
                  if (item.kind === "user")
                    return (
                      <div key={i} className="msg user">
                        <div className="user-stack">
                          {item.attachments && (
                            <div className="att-row">
                              {item.attachments.map((a) => <AttachmentChip key={a.name} att={a} />)}
                            </div>
                          )}
                          {item.text && <div className="bubble">{item.text}</div>}
                        </div>
                      </div>
                    );
                  if (item.kind === "tool") return <div key={i} className="msg steps"><ToolCard item={item} /></div>;
                  if (item.kind === "error") return <div key={i} className="msg"><div className="error-box">{item.text}</div></div>;
                  return (
                    <div key={i} className="msg assistant">
                      <Sparkle />
                      <div className="reply">{renderMarkdown(item.text)}</div>
                    </div>
                  );
                })}
                {busy && (
                  <div className="msg assistant working">
                    <Sparkle spinning />
                    <div className="reply muted">arbeitet …</div>
                  </div>
                )}
                <div ref={endRef} />
              </div>
            )}
          </div>
        </div>

        <footer className="composer-wrap">
          {voiceMode && (
            <div className={`voice-strip ${phase}`} role="status">
              <span className="bars" aria-hidden="true"><i /><i /><i /><i /><i /></span>
              <span className="voice-text">
                {phase === "listening" ? "Ich höre zu …" : phase === "transcribing" ? "Verstehe …" : phase === "thinking" ? "Denke nach …" : "Spreche …"}
              </span>
              {phase === "speaking" && (
                <button type="button" className="voice-end" onClick={interrupt} title="Vorlesen abbrechen und selbst sprechen">
                  Unterbrechen
                </button>
              )}
              <button type="button" className="voice-end" onClick={stopVoice}>Beenden</button>
            </div>
          )}
          {notice && (
            <div className="notice" role="status">
              <span>{notice}</span>
              <button type="button" onClick={() => setNotice("")} aria-label="Hinweis schließen"><Icon name="close" size={16} /></button>
            </div>
          )}
          <div className="composer-box" ref={composerRef}>
            {menu === "plus" && (
              <div className="popover plus-menu" role="menu">
                <button type="button" role="menuitem" onClick={() => fileRef.current?.click()}>
                  <Icon name="upload" size={20} />
                  <span className="pop-text">
                    <span>Vorlage hochladen</span>
                    <small>Bild, PDF, STL, STEP, Blender</small>
                  </span>
                </button>
                <button type="button" role="menuitemcheckbox" aria-checked={speakOut} onClick={() => setSpeakOut((v) => !v)} disabled={!canSpeak}>
                  <Icon name="speaker" size={20} />
                  <span className="pop-text">
                    <span>Antworten vorlesen</span>
                    <small>{canSpeak ? "Deutsche Sprachausgabe" : "Vom Browser nicht unterstützt"}</small>
                  </span>
                  {speakOut && <span className="pop-check"><Icon name="check" size={18} /></span>}
                </button>
              </div>
            )}
            {menu === "model" && models && (
              <div className="popover model-menu" role="listbox" aria-label="Modell">
                {models.models.map((m) => (
                  <button key={m.id} type="button" role="option" aria-selected={m.id === model}
                          className={m.id === model ? "selected" : ""}
                          onClick={() => {
                            setModel(m.id);
                            setMenu(null);
                          }}>
                    <span className="pop-text">
                      <span>{m.label}</span>
                      <small>{m.note}</small>
                    </span>
                    {m.id === model && <span className="pop-check"><Icon name="check" size={18} /></span>}
                  </button>
                ))}
              </div>
            )}

            <form
              className={`composer ${dragging ? "drag" : ""}`}
              onSubmit={(e) => {
                e.preventDefault();
                void send(input);
              }}
            >
              {(attachments.length > 0 || uploading) && (
                <div className="att-row pending">
                  {attachments.map((a) => (
                    <AttachmentChip key={a.name} att={a} onRemove={() => setAttachments((cur) => cur.filter((x) => x.name !== a.name))} />
                  ))}
                  {uploading && <span className="chip-att loading">Lade hoch …</span>}
                </div>
              )}
              <div className="composer-row">
                <button type="button" className={`round ${menu === "plus" ? "active" : ""}`} aria-label="Hinzufügen" aria-haspopup="menu"
                        onClick={() => setMenu((m) => (m === "plus" ? null : "plus"))}>
                  <Icon name="plus" />
                </button>
                <textarea
                  ref={taRef}
                  value={input}
                  rows={1}
                  placeholder={listening ? "Ich höre zu …" : transcribing ? "Erkenne Sprache …" : "Beschreibe, was gebaut werden soll"}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      void send(input);
                    }
                  }}
                />
                <button type="button" className="model-btn" aria-haspopup="listbox" disabled={!models || busy}
                        onClick={() => setMenu((m) => (m === "model" ? null : "model"))}>
                  <b>{current?.short ?? "Modell"}</b>
                  <Icon name="chevron" size={18} />
                </button>
                <button type="button" className={`round mic ${listening && !voiceMode ? "live" : ""}`} onClick={toggleDictation}
                        disabled={voiceMode || busy || transcribing} aria-label="Spracheingabe" aria-pressed={listening && !voiceMode}
                        title="Diktieren (Deutsch, lokal erkannt)">
                  <Icon name="mic" />
                </button>
                {busy ? (
                  <button type="button" className="send stop" onClick={() => abortRef.current?.abort()} aria-label="Stopp">
                    <Icon name="stop" size={20} />
                  </button>
                ) : canSend ? (
                  <button type="submit" className="send" aria-label="Senden">
                    <Icon name="send" size={20} />
                  </button>
                ) : (
                  <button type="button" className={`send voice ${voiceMode ? "on" : ""}`} onClick={toggleVoice}
                          aria-label={voiceMode ? "Sprachmodus beenden" : "Sprachmodus starten"} aria-pressed={voiceMode}
                          title="Sprachmodus: sprechen, Antwort wird vorgelesen">
                    <Icon name="wave" size={22} />
                  </button>
                )}
              </div>
            </form>
            <input ref={fileRef} type="file" accept={ACCEPT} multiple hidden onChange={(e) => e.target.files && void handleFiles(e.target.files)} />
          </div>
          <p className="hint">Die KI steuert ein echtes SolidWorks. Ergebnisse bitte prüfen. Kanalmaße sind Konzeptwerte.</p>
        </footer>
        {dragging && <div className="drop-overlay">Vorlage hier ablegen</div>}
      </div>
    </div>
  );
}
