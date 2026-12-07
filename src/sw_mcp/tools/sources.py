"""Quellen (Bild, PDF, STL, STEP, Blender) lesen und daraus in SolidWorks konstruieren.

Die Quellen werden NICHT in SolidWorks geöffnet, sondern hier ausgelesen und dienen als Vorlage.
"""
from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP, Image

from .. import cad, sources as src
from ..com_bridge import bridge
from ..helpers import UPLOAD_DIR
from .ducts import _new_part, _summary

import os


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def list_sources() -> list[dict]:
        """Listet die vom Nutzer hochgeladenen Quelldateien (Bild, PDF, STL, STEP, Blender) mit Typ und Größe."""
        if not os.path.isdir(UPLOAD_DIR):
            return []
        items = []
        for entry in sorted(os.scandir(UPLOAD_DIR), key=lambda e: -e.stat().st_mtime):
            ext = os.path.splitext(entry.name)[1].lower()
            if entry.is_file() and ext in src.KINDS:
                items.append({"name": entry.name, "typ": src.KINDS[ext], "groesse_kb": round(entry.stat().st_size / 1024)})
        return items

    @mcp.tool()
    async def analyze_source(name: str) -> dict:
        """Analysiert eine hochgeladene Quelle ohne SolidWorks. 3D-Dateien (STL, STEP, Blender): Maße in mm, Volumen,
        Körperzahl, bei STEP Zylinderflächen (Bohrungen/Zapfen), und bei Strangprofilen das Profil als Polygon.
        PDF: Seitenzahl und Text. Bild: Pixelgröße. name = Dateiname aus list_sources."""
        return src.analyze(src.source_path(name))

    @mcp.tool()
    async def source_images(name: str, page: int = 1) -> Image:
        """Bild der Quelle zum Ansehen: Bild/PDF-Seite (page ab 1) bzw. bei 3D-Dateien vier Ansichten (Iso, Front, Oben, Rechts)."""
        return Image(data=src.source_png(src.source_path(name), page), format="png")

    @mcp.tool()
    async def source_profile(name: str, axis: str = "z", position_percent: float = 50.0) -> dict:
        """Querschnitt einer 3D-Quelle (STL/STEP/Blender) senkrecht zur Achse (x, y oder z) an einer Position in Prozent der
        Länge. Liefert Konturen {aussen, loecher} als [u, v]-Punkte in mm, zentriert; direkt für sketch_add_polyline nutzbar."""
        return src.profile_at(src.source_path(name), axis.lower(), position_percent)

    @mcp.tool()
    async def build_from_source(name: str, achse: str | None = None, skalierung: float = 1.0, neues_teil: bool = True) -> dict:
        """Baut aus einer 3D-Quelle (STL/STEP/Blender), die ein Strangprofil ist, ein SolidWorks-Teil: Querschnitt skizzieren
        und über die Länge austragen (mittig zur Front-Ebene, Länge in Z). achse (x|y|z) erzwingt die Austragsrichtung der
        Quelle, sonst wird sie erkannt. skalierung skaliert alle Maße. Danach mit get_mass_properties gegen die Quelle prüfen."""

        path = src.source_path(name)
        if src.kind_of(path) not in ("mesh", "step", "blend"):
            raise ValueError("build_from_source funktioniert nur mit STL, STEP und Blender-Dateien.")
        mesh, _notes = src.load_mesh(path)
        only = src.AXES.index(achse.lower()) if achse else None
        prism = src.detect_prismatic(mesh, only)
        if prism is None:
            raise ValueError("Die Quelle ist kein Strangprofil (Querschnitt ändert sich" + (f" entlang {achse.upper()}" if achse else "") +
                             "). Mit analyze_source und source_profile den Aufbau ermitteln und mit Skizzen/Austrag/Schnitt nachbauen.")
        idx, axis_name = prism["achse_index"], prism["achse"]
        centers = [b["mitte_mm"] for b in prism["koerper"]]
        if max(centers) - min(centers) > 0.5:
            raise ValueError("Die Körper sitzen entlang der Achse versetzt zueinander; build_from_source kann das nicht abbilden. "
                             "Bitte mit source_profile und Skizzen/Austrag manuell aufbauen.")
        lo, hi = mesh.bounds
        u, v = src.PLANE_AXES[idx]
        cu, cv = float((lo[u] + hi[u]) / 2), float((lo[v] + hi[v]) / 2)
        factor = float(skalierung)
        jobs = []
        for b in prism["koerper"]:
            centered = src.center_contours(src.section_contours(b["body"], idx, b["mitte_mm"]), cu, cv)
            polygons = []
            for c in centered:
                polygons.append([(x * factor, y * factor) for x, y in c["aussen"]])
                polygons += [[(x * factor, y * factor) for x, y in hole] for hole in c["loecher"]]
            if polygons:
                jobs.append((polygons, b["laenge_mm"] * factor))
        if not jobs:
            raise ValueError("Kein Querschnitt gefunden.")

        def job(app: Any) -> dict:
            from ..helpers import active_model

            model = _new_part(app) if neues_teil else active_model(app)
            features = []
            for n, (polygons, length) in enumerate(jobs):
                cad.sketch_polygons(model, "front", polygons)
                features.append(cad.extrude(model, length, midplane=True, merge=(n == 0)))
            info = _summary(model)
            info.update(
                features=features, quelle=path.name, koerper=len(jobs),
                ausgetragen_entlang_quelle=axis_name.upper(),
                hinweis=("Profile liegen auf der Front-Ebene, die Länge läuft in Z. "
                         + ("" if axis_name == "z" else f"Die Quelle war entlang {axis_name.upper()} ausgerichtet und wurde auf Z gedreht.")),
            )
            vols = [float(b["body"].volume) for b in prism["koerper"] if b["body"].is_watertight]
            if vols:
                info["quelle_volumen_cm3"] = round(sum(vols) * factor**3 / 1000.0, 3)
            return info

        return bridge.run(job)
