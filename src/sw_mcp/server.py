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

from .tools import ducts, export, inspect, modeling, session, sources  # noqa: E402

INSTRUCTIONS = """\
Steuert SolidWorks 2026 auf diesem Rechner. Alle Längen in mm. Ablauf: new_part -> sketch_begin -> Geometrie ->
sketch_end -> extrude_boss/extrude_cut; danach get_bounding_box/get_mass_properties/screenshot zur Kontrolle.
Für Wandkanäle (Leitungsführungs-, Verdrahtungs-, Brüstungskanal), Endstücke, Bögen und ein vereinfachtes
Extrusionswerkzeug gibt es fertige Tools (create_duct, create_end_cap, create_bend, derive_extrusion_die).
Export mit export_file (step, stl, ...). Dateien landen im Ausgabeordner (Pfad steht in der Antwort).
Hochgeladene Quellen (Bild, PDF, STL, STEP, Blender) dienen als VORLAGE und werden nicht in SolidWorks geöffnet:
list_sources -> analyze_source -> source_images/source_profile ansehen -> mit den Modellier-Tools nachbauen
(bei Strangprofilen direkt build_from_source). Danach Maße/Volumen gegen die Quelle prüfen.
"""


def build() -> FastMCP:
    mcp = FastMCP("solidworks", instructions=INSTRUCTIONS)
    for module in (session, inspect, modeling, export, ducts, sources):
        module.register(mcp)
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
