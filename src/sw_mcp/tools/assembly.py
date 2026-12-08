"""Baugruppen: neue Baugruppe, Komponenten (einfügen, auflisten, verschieben, fixieren, löschen), Verknüpfungen."""
from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from .. import assembly
from ..com_bridge import bridge, cast, find_template
from ..helpers import active_model, resolve_input_path

REF_HELP = ('Referenz a/b: {"component": "Teil1-1", "face_point": [x,y,z]} (Fläche, Punkt in Baugruppen-mm genau '
            'darauf), {"component": ..., "edge_point": [x,y,z]} (Kante), {"component": ..., "plane": "front|top|right"} '
            '(Standardebene der Komponente) oder {"plane": "top"} (Ebene der Baugruppe).')


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def new_assembly() -> dict:
        """Legt eine neue, leere Baugruppe an (Standardvorlage) und macht sie aktiv. Danach component(action='insert')
        mit gespeicherten Teilen (save_document)."""

        def job(app: Any) -> dict:
            model = cast(app.NewDocument(find_template(app, "assembly"), 0, 0.0, 0.0), "IModelDoc2")
            if model is None:
                raise RuntimeError("NewDocument lieferte keine Baugruppe.")
            return {"titel": model.GetTitle()}

        return bridge.run(job)

    @mcp.tool()
    def component(action: str = "list", path: str | None = None, name: str | None = None, x_mm: float = 0.0,
                  y_mm: float = 0.0, z_mm: float = 0.0) -> Any:
        """Komponenten der aktiven Baugruppe. action='list': Name, Datei, fixiert, Ursprung (mm).
        action='insert': gespeichertes Teil/Baugruppe path (.sldprt/.sldasm, absolut oder Dateiname im Ausgabeordner)
        mit seinem Ursprung bei (x_mm, y_mm, z_mm) einfügen; die erste Komponente wird fixiert. Antwort enthält den
        Komponentennamen (z. B. 'Teil1-1') für mate.
        action='move': Komponente name nach (x_mm, y_mm, z_mm) verschieben (nicht fixiert, ohne Verknüpfungen, die das
        verhindern). action='fix' / 'float': fixieren bzw. lösen. action='delete': entfernen."""
        a = action.strip().lower()
        if a not in ("list", "insert", "move", "fix", "float", "delete"):
            raise ValueError("action muss list, insert, move, fix, float oder delete sein.")
        if a == "insert" and not path:
            raise ValueError("path angeben.")
        if a in ("move", "fix", "float", "delete") and not name:
            raise ValueError("name angeben (aus action='list').")

        def job(app: Any) -> Any:
            model = active_model(app)
            if a == "list":
                return assembly.list_components(model)
            if a == "insert":
                return assembly.insert(app, model, resolve_input_path(path), x_mm, y_mm, z_mm)
            if a == "move":
                return assembly.move(app, model, name, x_mm, y_mm, z_mm)
            if a in ("fix", "float"):
                return assembly.set_fixed(model, name, a == "fix")
            return assembly.delete(model, name)

        return bridge.run(job)

    @mcp.tool(description=(
        "Verknüpfung (Mate) zwischen zwei Referenzen in der aktiven Baugruppe. kind: coincident (Flächen/Ebenen "
        "aufeinander), concentric (zylindrische Flächen/Kanten koaxial), parallel, perpendicular, tangent, "
        "distance (distance_mm), angle (angle_deg), lock (starr verbinden). align: closest (Standard), aligned "
        "(Flächennormalen gleich gerichtet) oder anti_aligned (entgegengesetzt, z. B. Fläche liegt AUF Fläche); "
        "align wirkt bei ebenen Flächen/Ebenen, nicht bei concentric. flip=True kehrt die Seite bei distance/angle um. "
        + REF_HELP +
        " Typisch: Schraube/Bolzen ins Loch = concentric (Mantelfläche, Bohrungsfläche) + coincident mit "
        "align='anti_aligned' (Kopfunterseite auf Auflagefläche). Danach component(action='list'): z_achse zeigt die "
        "Lage, get_bounding_box die Gesamtmaße."))
    def mate(kind: str, a: dict, b: dict, distance_mm: float = 0.0, angle_deg: float = 0.0, align: str = "closest",
             flip: bool = False) -> str:
        k, al = kind.strip().lower(), align.strip().lower()
        return bridge.run(lambda app: assembly.mate(app, active_model(app), k, a, b, distance_mm, angle_deg, al, flip))
