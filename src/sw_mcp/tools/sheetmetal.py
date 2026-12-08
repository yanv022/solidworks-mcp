"""Blech in einem Tool: Basislasche, Kantenlasche, Saum, Abwickeln/Zurückbiegen, DXF der Abwicklung."""
from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from .. import sheetmetal
from ..com_bridge import bridge
from ..helpers import active_model, resolve_out_path

ACTIONS = ("base", "edge_flange", "hem", "flatten", "fold", "export_dxf")


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def sheet_metal(action: str, thickness_mm: float = 2.0, bend_radius_mm: float | None = None,
                    sketch: str | None = None, depth_mm: float = 0.0, midplane: bool = False,
                    k_factor: float = 0.5, reverse: bool = False, edge_points: list[list[float]] | None = None,
                    length_mm: float = 20.0, angle_deg: float = 90.0, flip: bool = False, hem_type: str = "closed",
                    gap_mm: float = 0.0, name: str = "abwicklung", bend_lines: bool = True) -> Any:
        """Blechteile.
        action='base': Basislasche aus der zuletzt geschlossenen Skizze (oder sketch='Skizze1'), Blechstärke
        thickness_mm, Biegeradius bend_radius_mm (Standard = Stärke), K-Faktor k_factor. Geschlossenes Profil ergibt
        eine ebene Platte; ein offener Linienzug (sketch_add_polyline closed=False) ein gekantetes Profil (L, U, Z),
        das um depth_mm ausgetragen wird (midplane=True symmetrisch). reverse=True legt die Stärke auf die andere
        Seite der Skizze.
        action='edge_flange': Lasche an Außenkanten, edge_points=[[x,y,z], ...] (mm, genau auf der Kante, z. B. aus
        get_bounding_box), Länge length_mm, Winkel angle_deg, flip=True biegt zur anderen Seite.
        action='hem': Saum an Außenkanten edge_points, hem_type closed|open|teardrop|rolled, Länge length_mm,
        gap_mm (open), bend_radius_mm (teardrop/rolled), reverse=True auf die andere Seite.
        action='flatten' / 'fold': Abwicklung zeigen / zurückbiegen (get_bounding_box zeigt dann die Zuschnittgröße).
        action='export_dxf': DXF der Abwicklung (Teil vorher speichern) unter name im Ausgabeordner, mit
        Biegelinien (bend_lines)."""
        a = action.strip().lower()
        if a not in ACTIONS:
            raise ValueError(f"action muss eines von {', '.join(ACTIONS)} sein.")

        def job(app: Any) -> Any:
            model = active_model(app)
            if a == "base":
                return sheetmetal.base_flange(model, sketch, thickness_mm, bend_radius_mm, depth_mm, k_factor,
                                              reverse, midplane)
            if a == "edge_flange":
                return sheetmetal.edge_flange(model, edge_points or [], length_mm, angle_deg, bend_radius_mm, flip)
            if a == "hem":
                return sheetmetal.hem(model, edge_points or [], hem_type.strip().lower(), length_mm, gap_mm,
                                      bend_radius_mm or 0.0, reverse)
            if a in ("flatten", "fold"):
                return sheetmetal.set_flat(model, a == "flatten")
            path = resolve_out_path(name if name.lower().endswith(".dxf") else name + ".dxf")
            return sheetmetal.export_flat_dxf(model, path, bend_lines)

        return bridge.run(job)
