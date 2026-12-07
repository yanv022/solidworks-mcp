"""Export in Austauschformate."""
from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..com_bridge import bridge
from ..helpers import active_model, resolve_out_path, save_as

FORMATS = {"step": ".step", "stl": ".stl", "iges": ".igs", "parasolid": ".x_t", "pdf": ".pdf", "dxf": ".dxf",
           "png": ".png", "sldprt": ".sldprt"}


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def export_file(format: str, name: str = "export") -> dict:
        """Exportiert das aktive Dokument. format: step, stl, iges, parasolid, png (Teile) bzw. pdf, dxf (Zeichnungen).
        name ohne Endung; relative Namen landen im Ausgabeordner (Standard ./out)."""

        def job(app: Any) -> dict:
            ext = FORMATS.get(format.lower())
            if ext is None:
                raise ValueError(f"format muss eines von {', '.join(FORMATS)} sein.")
            path = resolve_out_path(name if name.lower().endswith(ext) else name + ext)
            save_as(active_model(app), path)
            return {"datei": path}

        return bridge.run(job)
