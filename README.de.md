# SolidWorks-MCP für Wandkanäle

MCP-Server, der SolidWorks 2026 per COM steuert, plus eine Web-Oberfläche, mit der du statt Claude auch
Open-Source-Modelle über NVIDIA NIM verwenden kannst. Schwerpunkt: Prototypen für Leitungsführungs-,
Verdrahtungs- und Brüstungskanäle, Zubehör und ein vereinfachtes Extrusionswerkzeug.

```
SolidWorks 2026 ◄─ COM (pywin32) ─ sw-mcp (stdio) ◄─ Claude Code / Claude Desktop
                                        ▲
                                        └─ Web-Backend (FastAPI) ◄─ React-UI ; Backend ─► NVIDIA NIM
```

## Voraussetzungen

Windows, SolidWorks 2026 (lizenziert), [uv](https://docs.astral.sh/uv/), Node.js. Einmalig:

```bash
uv sync
cd web-ui && npm install && npm run build
```

## Mit Claude verbinden

**Claude Code / Code-Tab dieser App:** Die Datei `.mcp.json` im Projektordner registriert den Server `solidworks`.
Neue Sitzung im Ordner starten und die Rückfrage zur Freigabe des Servers bestätigen.

**Chat-Tab der Claude-Desktop-App:** Einstellungen → Entwickler → Konfiguration bearbeiten und diesen Block in
`claude_desktop_config.json` einfügen (Pfad ggf. anpassen), App neu starten:

```json
{
  "mcpServers": {
    "solidworks": {
      "command": "uv",
      "args": ["run", "--directory", "C:/pfad/zu/solidworks-mcp", "sw-mcp"]
    }
  }
}
```

Beispiel-Prompt: „Erzeuge einen Leitungsführungskanal 40×60 mm, 1 m lang, mit Deckel, und exportiere ihn als STEP.“

## Mit NVIDIA NIM (Web-UI)

1. Key auf <https://build.nvidia.com> erzeugen (beginnt mit `nvapi-`).
2. `.env.example` nach `.env` kopieren und `NVIDIA_API_KEY=` selbst eintragen. Die Datei ist gitignored, der Key
   bleibt im Backend und geht nie an den Browser.
3. Starten und <http://127.0.0.1:8000> öffnen:

```bash
uv run sw-web
```

Im Dropdown stehen genau drei Modelle (Liste `MODELS` in `src/sw_mcp/web/app.py`, Anzeigename ohne Parameterzahl).
Standard ist das erste, per `NIM_MODEL` in `.env` änderbar. Nur Modelle mit Tool-Calling funktionieren.

**Wichtig:** Der NIM-Katalog listet viele Modelle, die für deinen Account `404` liefern. Am 2026-11-11 waren nur
wenige erreichbar. Getestet mit allen 26 Tools:

| Anzeige | Modell-ID | Ergebnis |
|---|---|---|
| NVIDIA Nemotron 3.5 Lightning (Standard) | `nvidia/nemotron-3.5-lightning-30b-a3b` | Tool-Calls korrekt, Kanal/Düsenplatte/Export gebaut |
| NVIDIA Nemotron 3.5 Super | `nvidia/nemotron-3.5-super-vl-120b-a12b` | Tool-Call korrekt, langsam (ca. 30 s) |
| Mistral Large 4 | `mistralai/mistral-large-4-1t-a52b` | Tool-Call und Antwort korrekt, langsam (ca. 40 s; erster Aufruf kann in einen Timeout laufen) |

Nicht aufgenommen: `nemotron-3.5-bolt-e4b` (Tool-Call ok, schwächer), `nemotron-3-ultra-550b` (antwortet mit den
26 Tool-Schemas leer), `moonshotai/kimi-k3.1-pro` und `kimi-k2.6` (`404`).

Mit `uv run python scripts/probe_nim_catalog.py` (Key in `NVIDIA_API_KEY`) prüfst du, was dein Account aktuell
kann. Kleine Modelle rufen manchmal unnötige Tools auf (z. B. erst den Status prüfen); die fertigen Kanal-Tools
(`create_duct` usw.) fangen das weitgehend ab.

Änderungen am Frontend: `npm run watch` in `web-ui/` (baut bei jeder Änderung neu). `npm run dev` funktioniert in
diesem Ordner **nicht**, weil Vite den Pfad mit `#` nicht lädt; der Build ist davon nicht betroffen.

## Vorlagen hochladen: Bild, PDF, STL, STEP, Blender → 3D-Konstruktion

Im Chat über „+“ (oder per Drag & Drop) eine Vorlage hochladen und sagen, was daraus gebaut werden soll, z. B.
„Ich brauche die 3D-Konstruktion dazu.“ Die Vorlage wird **nicht in SolidWorks geöffnet**, sondern vom Server
ausgelesen; die KI baut daraus mit den SolidWorks-Tools ein neues Teil.

| Vorlage | Wie sie gelesen wird |
|---|---|
| STEP | OpenCASCADE: Maße, Volumen, Zylinderflächen (Bohrungen), Querschnitte |
| STL | Netz: Maße, Volumen (wenn geschlossen), Querschnitte. STL hat keine Einheit, es wird mm angenommen |
| Blender (`.blend`) | Blender (lokal installiert) wandelt die Szene im Hintergrund um; Einheit aus der Szene (1 BU = Skala × 1 m) |
| PDF | Text und Seitenbilder (Zeichnungen); braucht ein Bildmodell |
| PNG/JPG | geht direkt an ein Bildmodell (Super oder Mistral); mit Lightning schaltet die Oberfläche automatisch um |

Für Strangprofile (konstanter Querschnitt, z. B. Kanäle) baut `build_from_source` das Teil direkt und exakt
(getestet: STEP, STL und Blender ergeben dasselbe Volumen wie die Quelle). Andere Formen muss die KI mit
`source_profile` und den Skizzen-Tools nachbauen; das klappt bei einfachen Körpern, bei freien Formen nicht
zuverlässig. Maße aus Bildern und Zeichnungen sind nur so gut wie das Bildmodell sie liest.

## Sprachmodus (Deutsch)

- **Mikrofon** diktiert in das Textfeld: aufnehmen, die Aufnahme endet nach einer Sprechpause (oder per erneutem Klick).
- **Wellen-Knopf** (erscheint, wenn das Textfeld leer ist) startet den Sprachmodus: sprechen → Auftrag wird gesendet →
  Antwort wird auf Deutsch vorgelesen → es hört wieder zu. Nach dreimal Stille endet er; „Beenden“ stoppt ihn sofort.
- Im „+“-Menü schaltet „Antworten vorlesen“ die Sprachausgabe auch ohne Sprachmodus ein.
- **Erkennung lokal:** Die Oberfläche nimmt selbst auf (MediaRecorder) und schickt die Aufnahme an `/api/transcribe`;
  dort erkennt **Whisper** (`faster-whisper`, Modell `small`, CPU) den deutschen Text. Kein Internet und kein Cloud-Dienst
  nötig, kein Audio verlässt den Rechner. Das Modell (ca. 460 MB) wird beim ersten Start einmalig von Hugging Face geladen
  (`WHISPER_MODEL=base|small|medium` in `.env`; Vokabular in `WHISPER_PROMPT` in `src/sw_mcp/web/app.py`).
  Dadurch läuft die Spracheingabe auch im SolidWorks-Panel, wo die Browser-Spracherkennung „network“ meldet.
- Getestet mit echtem deutschem Audio (Windows-Stimme „Hedda“) über die komplette Kette: Aufnahme, Pausenerkennung, Upload,
  Whisper, Antwort, Vorlesen, erneutes Zuhören. **Nicht getestet:** ein echtes Mikrofon und die Mikrofonfreigabe im
  SolidWorks-Panel. Die Sprachausgabe nutzt die Windows-Stimmen des Browsers.

## Exporte verwalten

Die Seitenleiste listet die Ergebnisdateien aus `out/` (neueste zuerst, mit Größe und Alter; temporäre `~$…`-Dateien von
SolidWorks werden ausgeblendet). Bei mehr als 6 Dateien gibt es „Alle anzeigen“ und eine Suche. Mit dem × (beim
Darüberfahren) löschst du eine Datei nach Rückfrage. **„Bereinigen“** löscht alles, was älter als 7, 30 oder 90 Tage ist:
erst eine Vorschau (Anzahl und Größe, einschließlich hochgeladener Vorlagen), dann Bestätigung. Gelöscht wird endgültig
(kein Papierkorb); Dateien, die SolidWorks gerade geöffnet hat, werden übersprungen.

## Chat direkt in SolidWorks (Add-in)

Ein SolidWorks-Add-in zeigt dieselbe Oberfläche als Tab **„KI-Assistent“** im Task Pane (rechts, unterhalb der
anderen Tabs, violetter Stern). Der Chat läuft also neben dem Modell; die KI baut live in der offenen Sitzung.

- **Bauen:** `powershell -File addin\build.ps1` (Roslyn-Compiler der Visual Studio Build Tools, kein .NET SDK nötig;
  WebView2-Bibliotheken liegen in `addin\lib`).
- **Installieren:** `powershell -File addin\install.ps1`. Fragt einmal nach Administratorrechten (Eintrag in der
  Registry, `RegAsm /codebase`). Danach SolidWorks neu starten. Entfernen: `addin\uninstall.ps1`.
- **Backend:** Das Add-in nutzt `http://127.0.0.1:8000`. Läuft dort nichts, startet es `uv run sw-web` selbst
  (Pfade in `%LOCALAPPDATA%\SwChat\config.txt`) und beendet es mit SolidWorks wieder. Dafür muss der NVIDIA-Key in
  der `.env` im Projektordner stehen. Protokolle: `%LOCALAPPDATA%\SwChat\addin.log` und `backend.log`.
- **Knöpfe im Panel:** „Neu laden“ und „Im Browser öffnen“ (Rückfalloption, falls die eingebettete Ansicht Probleme macht).
- **Grenzen:** Nur SolidWorks 2026, 64 Bit, Windows. Das Mikrofon wird für die eigene Oberfläche freigegeben; die
  Erkennung läuft lokal über Whisper (siehe Sprachmodus), ob die Freigabe im Panel mit einem echten Mikrofon klappt,
  ist **nicht getestet** (sonst „Im Browser öffnen“). Windows muss Desktop-Apps den Mikrofonzugriff erlauben.
  Beim Neubau der DLL muss SolidWorks geschlossen sein. Studentenversion: nicht für kommerziellen Einsatz.

## Tools (55)

| Gruppe | Tools |
|---|---|
| Sitzung | `sw_status`, `list_documents`, `new_part`, `open_document`, `save_document`, `close_document`, `rebuild`, `screenshot`, `set_camera`, `set_appearance` |
| Auslesen/Ändern | `get_feature_tree`, `get_mass_properties`, `get_bounding_box`, `list_dimensions`, `set_dimension` |
| Modellieren | `sketch_begin` (Standard-, versetzte, geneigte Ebene oder Modellfläche), `sketch_add_polyline`, `sketch_add_polyline_array`, `sketch_add_rectangle`, `sketch_add_rectangle_array`, `sketch_add_circle`, `sketch_add_circle_array`, `sketch_add_arc`, `sketch_add_centerline`, `sketch_end`, `extrude_boss`, `extrude_cut`, `revolve_boss`, `revolve_cut` (Rechtecke, Kreise und Bögen werden bemaßt und sind mit `set_dimension` änderbar) |
| Features | `edge_feature` (Verrundung/Fase), `mirror_feature`, `pattern` (linear/kreisförmig), `shell`, `material` (auflisten/zuweisen), `delete_feature`, `sweep`, `loft`, `rib`, `hole` (ISO-Bohrungsassistent: einfach, Senkung, Kegelsenkung, Gewinde) |
| Baugruppen | `new_assembly`, `component` (einfügen, auflisten, verschieben, fixieren, lösen, löschen), `mate` (deckungsgleich, konzentrisch, parallel, senkrecht, tangential, Abstand, Winkel, starr) |
| Blech | `sheet_metal`: Basislasche aus geschlossener Skizze (Platte) oder offenem Linienzug (L-, U-, Z-Profil), Kantenlaschen und Säume an gewählten Kanten, Abwickeln/Zurückbiegen, DXF der Abwicklung mit Biegelinien |
| Zeichnungen | `create_drawing` (Projektionsmethode 1 nach ISO/DIN oder 3 nach ANSI, A4–A0 mit Schriftfeld, drei Ansichten + Isometrie, automatischer Maßstab, Modellbemaßungen und Bohrungsbeschriftungen; als .slddrw gespeichert) |
| Export | `export_file` (step, stl, iges, parasolid, png, pdf, dxf) – Dateien landen in `out/` |
| Kanäle | `list_duct_presets`, `create_duct`, `create_end_cap`, `create_bend`, `derive_extrusion_die` |
| Vorlagen | `list_sources`, `analyze_source`, `source_images`, `source_profile`, `build_from_source` |

Alle Längen in mm. Die Kanalmaße (Presets) sind Konzept-Richtwerte, **keine** GGK-Herstellerdaten; die
Produktseite nennt keine vollständigen Querschnitte.

## Grenzen

- Kanäle: Unterteil mit Rastnasen und Deckel mit Rasthaken liegen als zwei Körper in einem Teil (keine
  Baugruppe mit Verknüpfungen). Der Rastsitz ist als Konzept modelliert, nicht als Federberechnung.
- Zubehör: Endstück und flacher 90°-Bogen. Innen-/Außenecken, T-Stücke und Winkel-Deckel gibt es nicht.
- Extrusionswerkzeug: nur eine Düsenplatte mit Profil-Durchbruch (Aufmaß in %), Bohrbild; kein Dorn, keine
  Einlaufgeometrie, keine Fase/Verrundung. Konzeptmodell, nicht fertigungsreif.
- Keine freie API-Code-Ausführung.
- Zeichnungen übernehmen die im Modell gespeicherten Maße: Rechtecke (Breite, Höhe), Kreise (Durchmesser), Bögen
  (Radius), Linienzüge mit `dimension=True`, Tiefen, Verrundungen, Bohrungen. Lagemaße zwischen Skizzenelementen
  fehlen und werden in SolidWorks ergänzt. Baugruppen: gespeicherte Teile einfügen und
  Standardverknüpfungen; keine Zahnrad-/Kurvenverknüpfungen, Explosionsansichten oder Kollisionsprüfung.
- Blech: Basislasche, gerade Kantenlaschen und Säume; keine Gehrungslaschen, skizzierten Biegungen, Umformwerkzeuge
  oder Blechdickentabellen.
- Vorlagen: `build_from_source` nur für Strangprofile; kein Import von STEP/STL in SolidWorks (bewusst: Vorlagen sind
  Quellen, keine Bearbeitungsobjekte). Blender-Szenen: nur sichtbare Mesh-Objekte, Einheit laut Szene.
- Nach Änderungen an Paketen: `uv sync` schlägt fehl, solange ein MCP-Server (Claude Code/Desktop) die Datei
  `.venv\\Scripts\\sw-mcp.exe` offen hält. Dann Claude beenden oder `uv pip install <paket>` benutzen.
- Masse nutzt die Dichte des Teils (Standard 1000 kg/m³, solange kein Material gesetzt ist).

## Entwicklung

```bash
uv run pytest                          # Profilgeometrie (ohne SolidWorks)
uv run python scripts/smoke_test.py    # End-to-End gegen laufendes SolidWorks (basis kanal verdrahtung zubehoer werkzeug)
uv run python scripts/fake_nim.py      # Fake-NIM (Port 8765) zum Testen ohne Key:
                                       #   NVIDIA_API_KEY=test NIM_BASE_URL=http://127.0.0.1:8765/v1 uv run sw-web
```

Hinweis zur COM-Anbindung: Rückgabeobjekte der SolidWorks-API kommen untypisiert an und werden in
`com_bridge.cast` / `helpers.py` in die typisierten makepy-Wrapper gewandelt; sonst sind Aufrufe wie `GetTitle()`
fehlerhaft.
