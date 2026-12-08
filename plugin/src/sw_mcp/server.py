"""MCP-Server für SolidWorks (stdio)."""
from __future__ import annotations

import os

# Schwere Bibliotheken (native DLLs) VOR dem Start der COM- und stdio-Threads laden: Im laufenden stdio-Server blieb
# das erste Laden der numpy-DLL sonst hängen und der erste Quellen-Aufruf kam nie zurück. Kostet ca. 6 s beim Start.
if not os.environ.get("SW_MCP_NO_PRELOAD"):
    for _module in ("numpy", "shapely.geometry", "scipy.spatial", "trimesh", "pymupdf", "matplotlib.pyplot",
                    "OCP.STEPControl", "OCP.BRepMesh", "OCP.BRepAdaptor", "OCP.BRepGProp"):
        try:
            __import__(_module)
        except Exception:  # noqa: BLE001 - optionale Quellen-Funktionen, Server startet trotzdem
            pass

from mcp.server.fastmcp import FastMCP  # noqa: E402

from .tools import (  # noqa: E402
    assembly, drawing, ducts, export, features, inspect, modeling, session, sheetmetal, sources)

INSTRUCTIONS = """\
Steuert SolidWorks 2026 auf diesem Rechner. Alle Längen in mm. Ablauf: new_part -> sketch_begin -> Geometrie ->
sketch_end -> extrude_boss/extrude_cut oder revolve_boss/revolve_cut (Mittellinie in der Skizze); danach get_bounding_box/get_mass_properties/screenshot zur Kontrolle.
Für Wandkanäle (Leitungsführungs-, Verdrahtungs-, Brüstungskanal), Endstücke, Bögen und ein vereinfachtes
Extrusionswerkzeug gibt es fertige Tools (create_duct, create_end_cap, create_bend, derive_extrusion_die).
sketch_begin kann Ebenen versetzen (offset_mm) und neigen (angle_deg + axis); set_appearance(feature=...) färbt
einzelne Features; sketch_begin(face_point=[x,y,z]) skizziert auf einer Modellfläche.
Nachbearbeitung: edge_feature (Verrundung/Fase, Kanten per Feature oder Punkt), mirror_feature, pattern
(linear/circular), shell, material (list/set), delete_feature, sweep, loft, rib, hole (ISO-Bohrungen).
Baugruppen: Teile speichern (save_document) -> new_assembly -> component(action='insert') -> mate (concentric,
coincident, distance, ...); get_bounding_box/get_mass_properties/export_file funktionieren auch für Baugruppen.
Blech: Skizze -> sheet_metal('base') -> 'edge_flange'/'hem' -> speichern -> 'export_dxf' (Abwicklung). Zeichnung: Teil/Baugruppe speichern -> create_drawing -> save_document('x.slddrw') -> export_file('pdf'/'dxf'). Feature-Namen liefert get_feature_tree. Export mit export_file (step, stl, ...). Dateien landen im Ausgabeordner (Pfad steht in der Antwort).
Hochgeladene Quellen (Bild, PDF, STL, STEP, Blender) dienen als VORLAGE und werden nicht in SolidWorks geöffnet:
list_sources -> analyze_source -> source_images/source_profile ansehen -> mit den Modellier-Tools nachbauen
(bei Strangprofilen direkt build_from_source). Danach Maße/Volumen gegen die Quelle prüfen.
"""


# Titel und Hinweise für Clients (MCP-Tool-Annotations). Art: "read" = nur lesen, "add" = fügt hinzu oder ändert die
# Ansicht, ohne etwas zu verlieren, "destructive" = kann ungespeicherte Arbeit verwerfen, Geometrie entfernen oder
# Dateien überschreiben.
TOOL_META: dict[str, tuple[str, str]] = {
    "sw_status": ("SolidWorks status", "read"),
    "list_documents": ("List open documents", "read"),
    "new_part": ("New part", "add"),
    "open_document": ("Open document", "add"),
    "save_document": ("Save document", "destructive"),
    "close_document": ("Close document without saving", "destructive"),
    "rebuild": ("Rebuild document", "add"),
    "screenshot": ("Screenshot", "read"),
    "set_camera": ("Set camera view", "add"),
    "set_appearance": ("Set appearance", "add"),
    "get_feature_tree": ("Get feature tree", "read"),
    "get_mass_properties": ("Get mass properties", "read"),
    "get_bounding_box": ("Get bounding box", "read"),
    "list_dimensions": ("List dimensions", "read"),
    "set_dimension": ("Change dimension", "destructive"),
    "sketch_begin": ("Begin sketch", "add"),
    "sketch_add_polyline": ("Add polyline", "add"),
    "sketch_add_polyline_array": ("Add polyline pattern", "add"),
    "sketch_add_rectangle": ("Add rectangle", "add"),
    "sketch_add_rectangle_array": ("Add rectangle pattern", "add"),
    "sketch_add_circle": ("Add circle", "add"),
    "sketch_add_circle_array": ("Add circle pattern", "add"),
    "sketch_add_centerline": ("Add centerline", "add"),
    "sketch_add_arc": ("Add arc", "add"),
    "sketch_end": ("End sketch", "add"),
    "extrude_boss": ("Extrude boss", "add"),
    "extrude_cut": ("Extruded cut", "destructive"),
    "revolve_boss": ("Revolve boss", "add"),
    "revolve_cut": ("Revolved cut", "destructive"),
    "delete_feature": ("Delete feature", "destructive"),
    "edge_feature": ("Fillet or chamfer edges", "add"),
    "mirror_feature": ("Mirror features", "add"),
    "pattern": ("Linear or circular pattern", "add"),
    "shell": ("Shell part", "destructive"),
    "material": ("List or set material", "add"),
    "sweep": ("Sweep along path", "add"),
    "loft": ("Loft between profiles", "add"),
    "rib": ("Rib", "add"),
    "hole": ("Hole wizard", "add"),
    "new_assembly": ("New assembly", "add"),
    "component": ("Assembly components", "destructive"),
    "mate": ("Add mate", "add"),
    "create_drawing": ("Create drawing", "add"),
    "sheet_metal": ("Sheet metal", "add"),
    "export_file": ("Export file", "destructive"),
    "list_duct_presets": ("List duct presets", "read"),
    "create_duct": ("Create duct", "add"),
    "create_end_cap": ("Create end cap", "add"),
    "create_bend": ("Create bend", "add"),
    "derive_extrusion_die": ("Derive extrusion die", "add"),
    "list_sources": ("List reference files", "read"),
    "analyze_source": ("Analyze reference file", "read"),
    "source_images": ("Show reference images", "read"),
    "source_profile": ("Reference cross-section", "read"),
    "build_from_source": ("Build part from reference", "add"),
}


def _annotate(mcp: FastMCP) -> None:
    from mcp.types import ToolAnnotations

    for name, tool in mcp._tool_manager._tools.items():
        title, kind = TOOL_META[name]  # KeyError = neues Tool ohne Eintrag in TOOL_META
        tool.title = title
        tool.annotations = ToolAnnotations(title=title, readOnlyHint=kind == "read",
                                           destructiveHint=kind == "destructive", openWorldHint=False)


def build() -> FastMCP:
    mcp = FastMCP("solidworks", instructions=INSTRUCTIONS)
    for module in (session, inspect, modeling, features, sheetmetal, assembly, drawing, export, ducts, sources):
        module.register(mcp)
    _annotate(mcp)
    return mcp


def _protect_stdio() -> None:
    """Native Bibliotheken (z. B. OpenCASCADE beim STEP-Lesen) schreiben direkt auf Dateideskriptor 1 und würden die
    JSON-RPC-Antworten des stdio-Servers zerstören. Deskriptor 1 zeigt deshalb auf stderr; das MCP-Protokoll bekommt
    eine Kopie des echten stdout."""
    import io
    import os
    import sys

    sys.stdout.flush()
    protocol_fd = os.dup(1)
    os.dup2(2, 1)
    sys.stdout = io.TextIOWrapper(os.fdopen(protocol_fd, "wb"), encoding="utf-8", newline="\n", write_through=True)


def main() -> None:
    _protect_stdio()
    build().run()  # stdio


if __name__ == "__main__":
    main()
