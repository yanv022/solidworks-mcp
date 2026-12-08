# SolidWorks MCP

An [MCP](https://modelcontextprotocol.io) server that lets an AI assistant (Claude Code, Claude Desktop, or any MCP
client) drive **SolidWorks 2026** on your own Windows PC: sketches, extrusions, measurements, exports, and ready-made
tools for cable ducts (wiring ducts, trunking, end caps, bends, a simplified extrusion die).

```
SolidWorks 2026 ◄─ COM (pywin32) ─ sw-mcp (stdio) ◄─ Claude Code / Claude Desktop / any MCP client
```

> Deutsche Dokumentation mit allen Details: [README.de.md](README.de.md)

The server runs **locally** and controls the SolidWorks installation on the same machine. Nothing is hosted; each user
runs it with their own SolidWorks licence.

## Requirements

- Windows 10/11, 64-bit
- SolidWorks 2026, licensed and installed
- [uv](https://docs.astral.sh/uv/) (it installs the right Python, 3.11, by itself); not needed for the Claude Desktop extension

## Install in Claude Desktop (easiest)

1. Download `solidworks-mcp-<version>.mcpb` from the
   [latest release](https://github.com/yanv022/solidworks-mcp/releases/latest).
2. In Claude Desktop open **Settings → Desktop app → Extensions** (German: *Einstellungen → Desktop-App →
   Erweiterungen → Verwalten*).
3. Drag the `.mcpb` file onto that page, or click **Advanced settings** (*Erweiterte Einstellungen*) and choose
   **Install extension…** to pick the file. Confirm with **Install**.
4. Optionally pick the **output folder** for exports (default: `Documents\SolidWorks MCP`).
5. Ask Claude something like "Check the SolidWorks status."

Double-clicking the file does not work with every Claude Desktop installation (the Microsoft Store version does not
open `.mcpb` files). If dragging does nothing, move the file to a folder whose path has no `#` character, such as
Downloads, and try again.

You don't need Python or uv: Claude Desktop installs them itself. The **first start downloads about 900 MB**
(Python, OpenCASCADE, numpy, …) and can take **5–10 minutes**; later starts take a few seconds. If the first tool
call times out during that install, just ask again once it is done.

To build the extension yourself: `uv run python scripts/build_mcpb.py` (needs Node.js), which writes
`dist/solidworks-mcp-<version>.mcpb`.

## Quick start from source (Claude Code, other MCP clients)

**1. Get the code and install the dependencies**

```powershell
git clone https://github.com/yanv022/solidworks-mcp.git
cd solidworks-mcp
uv sync
```

**2. Connect it to your AI client**

*Claude Code:* the repository already contains `.mcp.json`. Start Claude Code inside the `solidworks-mcp` folder and
approve the `solidworks` server when asked.

*Claude Desktop:* Settings → Developer → Edit Config, add this block to `claude_desktop_config.json` (use your own
path), then restart the app:

```json
{
  "mcpServers": {
    "solidworks": {
      "command": "uv",
      "args": ["run", "--directory", "C:/path/to/solidworks-mcp", "sw-mcp"]
    }
  }
}
```

**3. Try it**

Start SolidWorks (or let the server start it), then ask for example:

- "Check the SolidWorks status and create a new part."
- "Create a 40×60 mm wiring duct, 1 m long, with a cover, and export it as STEP."
- "Make a 100 × 50 × 20 mm block with a 10 mm hole in the middle and give me its mass."

Exported files land in the `out/` folder of the project. All lengths are in millimetres.

## Tools (55)

| Group | Tools |
|---|---|
| Session | `sw_status`, `list_documents`, `new_part`, `open_document`, `save_document`, `close_document`, `rebuild`, `screenshot`, `set_camera`, `set_appearance` (whole part or one feature) |
| Inspect / edit | `get_feature_tree`, `get_mass_properties`, `get_bounding_box`, `list_dimensions`, `set_dimension` |
| Modelling | `sketch_begin` (standard, offset or inclined plane, or a model face), `sketch_add_polyline`, `sketch_add_polyline_array`, `sketch_add_rectangle`, `sketch_add_rectangle_array`, `sketch_add_circle`, `sketch_add_circle_array`, `sketch_add_arc`, `sketch_add_centerline`, `sketch_end`, `extrude_boss`, `extrude_cut`, `revolve_boss`, `revolve_cut` (rectangles, circles and arcs get driving dimensions, editable with `set_dimension`) |
| Features | `edge_feature` (fillet or chamfer), `mirror_feature`, `pattern` (linear or circular), `shell`, `material` (list or set), `delete_feature`, `sweep`, `loft`, `rib`, `hole` (ISO hole wizard: simple, counterbore, countersink, tapped) |
| Assemblies | `new_assembly`, `component` (insert, list, move, fix, float, delete), `mate` (coincident, concentric, parallel, perpendicular, tangent, distance, angle, lock) |
| Sheet metal | `sheet_metal`: base flange from a closed sketch (plate) or an open polyline (L, U, Z profile), edge flanges and hems on picked edges, flatten/fold, flat-pattern DXF with bend lines |
| Drawings | `create_drawing` (ISO/DIN or ANSI projection, A4–A0 with title block, three views + isometric, automatic scale, model dimensions and hole callouts; saved as .slddrw) |
| Export | `export_file` (step, stl, iges, parasolid, png, pdf, dxf) |
| Ducts | `list_duct_presets`, `create_duct`, `create_end_cap`, `create_bend`, `derive_extrusion_die` |
| Reference files | `list_sources`, `analyze_source`, `source_images`, `source_profile`, `build_from_source` |

**Reference files:** an image, PDF, STL, STEP or Blender file can serve as a template. The server reads it
(dimensions, volume, cross-sections) and the AI rebuilds the part with the modelling tools. For constant-profile parts
`build_from_source` builds it directly.

Tool descriptions and server messages are in German; the AI understands requests in any language.

## Optional extras

These are not needed for the MCP server. Details are in [README.de.md](README.de.md).

- **Web UI with NVIDIA NIM** (`uv run sw-web`, then open <http://127.0.0.1:8000>): a chat interface that uses
  open models through NVIDIA NIM instead of Claude, with file upload and German voice input (local Whisper).
  Build the frontend once with `cd web-ui && npm install && npm run build`.
- **SolidWorks add-in** (`addin/`): shows the web UI as a task-pane tab inside SolidWorks.
  Build with `powershell -File addin\build.ps1` (needs Visual Studio Build Tools 2022), install with
  `powershell -File addin\install.ps1`.

### API keys

Only the web UI needs a key. Copy `.env.example` to `.env` and put your own key there:

```powershell
Copy-Item .env.example .env
```

`.env` is listed in `.gitignore` and is never committed. The key stays in the local backend and is never sent to
the browser. Never paste a key into an issue, a commit or `.env.example`.

## Limits

- Concept models, not production-ready: duct dimensions are guide values, not manufacturer data.
- No arbitrary API code execution.
- Drawings carry the dimensions stored in the model: rectangles (width, height), circles (diameter), arcs (radius),
  polylines when `dimension=True`, extrusion depths, fillets and holes. Positions between sketch elements are not
  dimensioned; add those in SolidWorks. Assemblies cover inserting saved parts and the basic mates;
  no gears, cams, exploded views or interference check.
- Sheet metal: base flange, straight edge flanges and hems; no miter flanges, sketched bends, forming tools or
  gauge tables.
- Edges and faces are picked by a point that lies exactly on them (or all edges of a feature, or a standard plane);
  patterns and mirrors use the model axes and standard planes.
- A failed extrude, cut or revolve removes the sketch it consumed, so no loose sketches stay in the tree.
- `build_from_source` handles constant-profile parts only.
- While Claude Code or Claude Desktop runs the server, `uv sync` can fail because `.venv\Scripts\sw-mcp.exe` is in
  use. Close the client first.

## Development

```powershell
uv run pytest                          # profile geometry, no SolidWorks needed
uv run python scripts/smoke_test.py    # end-to-end against a running SolidWorks
```

## Licence and disclaimer

MIT, see [LICENSE](LICENSE). SOLIDWORKS is a trademark of Dassault Systèmes. This project is independent and is not
affiliated with or endorsed by Dassault Systèmes. Microsoft WebView2 libraries in `addin/lib` are distributed under
their own licence (`addin/lib/WebView2-LICENSE.txt`).
