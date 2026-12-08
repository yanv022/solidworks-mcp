# DuctForge

DuctForge lets Claude drive **SOLIDWORKS 2026** on your own Windows PC. Claude can create parts, sketch, extrude and
cut, read mass properties and bounding boxes, take screenshots, and export to STEP, STL, IGES, Parasolid, PDF or DXF.
Ready-made tools build wiring ducts, cable trunking, end caps, bends and a simplified extrusion die. Images, PDFs,
STL, STEP and Blender files can serve as templates that Claude measures and rebuilds.

DuctForge is an independent open-source project. It is not affiliated with or endorsed by Dassault Systèmes.
SOLIDWORKS is a trademark of Dassault Systèmes.

## Requirements

- Windows 10 or 11, 64-bit. The plugin does not work on macOS or Linux.
- SOLIDWORKS 2026, installed and licensed on the same PC.
- [uv](https://docs.astral.sh/uv/), the Python package manager. Install it once with
  `winget install --id=astral-sh.uv -e`.
- Works in **Claude Code** and in **Cowork sessions that run on your computer**. It does not run in Claude chat,
  because chat cannot reach programs on your PC.

## Install

In Claude Code:

```
/plugin install ductforge --marketplace yanv022/solidworks-mcp
```

## Getting started

After installing the plugin, ask Claude for example:

- "Check the SOLIDWORKS status and create a new part."
- "Create a 40×60 mm wiring duct, 1 m long, with a cover, and export it as STEP."
- "Make a 100 × 50 × 20 mm block with a 10 mm hole in the middle and give me its mass."

All lengths are in millimetres. Exported files are saved in `Documents\DuctForge`.

## What the plugin runs, downloads and writes

- **Starts:** a local MCP server, `uv run --locked` on `main.py` in the plugin folder. It talks to Claude over stdio
  only and opens no network port.
- **Downloads, first start only:** uv installs Python 3.11 and the pinned packages listed in `uv.lock` (about 900 MB:
  OpenCASCADE, numpy, scipy, pymupdf, trimesh, pywin32, …) from PyPI and the official uv Python builds. The first
  start can take 5–10 minutes. The environment is kept in the plugin's data folder, not in the plugin itself.
- **Controls:** SOLIDWORKS through its Windows COM interface. If SOLIDWORKS is not running, the server starts it.
- **May start:** Blender in the background, only when you ask Claude to read a `.blend` file. It looks for Blender in
  `C:\Program Files\Blender Foundation` or at the path in the `BLENDER_EXE` environment variable.
- **Reads:** documents and reference files that you point Claude to.
- **Writes:** exports and saved documents to `Documents\DuctForge` (or the folder in the `SW_MCP_OUT_DIR` environment
  variable), and files you explicitly ask to save elsewhere. Some tools overwrite files or close documents without
  saving; they carry the MCP `destructiveHint`, so your client can ask for confirmation first.
- **Sends:** nothing. The server has no telemetry, collects no personal data and makes no network requests of its own.

## Tools

Session (`sw_status`, `new_part`, `open_document`, `save_document`, `close_document`, `rebuild`, `screenshot`,
`set_camera`, `set_appearance`, `list_documents`), inspection (`get_feature_tree`, `get_mass_properties`,
`get_bounding_box`, `list_dimensions`, `set_dimension`), modelling (sketches on standard, offset or inclined planes or on model faces, lines, rectangles, circles, arcs with driving dimensions,
`extrude_boss`, `extrude_cut`, `revolve_boss`, `revolve_cut`; colours per part or per feature), features
(`edge_feature` for fillets and chamfers, `mirror_feature`, `pattern`, `shell`, `material`, `delete_feature`, `sweep`, `loft`, `rib`, `hole` for ISO holes), sheet metal (`sheet_metal`: base flange, edge flanges, hems, flatten, flat-pattern DXF), assemblies (`new_assembly`, `component`, `mate`), drawings (`create_drawing`),
export (`export_file`), ducts (`list_duct_presets`, `create_duct`, `create_end_cap`, `create_bend`,
`derive_extrusion_die`) and reference files (`list_sources`, `analyze_source`, `source_images`, `source_profile`,
`build_from_source`). Tool descriptions are in German; requests work in any language.

## Limits

Models are concepts, not production-ready parts: duct sizes are guide values, not manufacturer data. Drawings carry only the
dimensions stored in the model. There is no arbitrary code execution inside SOLIDWORKS.

## Support and licence

Source code, issues and full documentation: <https://github.com/yanv022/solidworks-mcp>. Licence: MIT.
