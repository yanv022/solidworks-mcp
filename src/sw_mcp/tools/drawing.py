"""Zeichnungsableitung aus dem aktiven Teil oder der aktiven Baugruppe."""
from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from .. import drawing
from ..com_bridge import bridge
from ..helpers import active_model


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def create_drawing(sheet: str = "A3", scale: str | None = None, first_angle: bool = True, isometric: bool = True,
                       dimensions: bool = True, display: str = "hidden", path: str | None = None) -> dict:
        """Zeichnung aus dem aktiven, gespeicherten Teil bzw. der Baugruppe: Vorder-, Drauf- und Seitenansicht
        (first_angle=True: Projektionsmethode 1 nach ISO/DIN, False: Methode 3 nach ANSI), optional Isometrie,
        Modellbemaßungen und Bohrungsbeschriftungen. sheet: A4, A3, A2, A1, A0 (quer). scale=None lässt SolidWorks einen
        passenden Normmaßstab wählen (empfohlen); eine Vorgabe wie '1:2' wird erzwungen, die Ansichten können sich dann
        überlappen. display: hidden (verdeckte Kanten ausgeblendet),
        visible (grau sichtbar), wireframe, shaded. Die Zeichnung wird gespeichert (path, sonst neben dem Modell mit
        gleichem Namen, ohne Überschreiben) und ist danach das aktive Dokument: export_file('pdf') oder ('dxf')."""
        sc = None
        if scale:
            try:
                a, b = (int(v) for v in scale.replace(" ", "").split(":"))
                sc = (a, b)
            except ValueError:
                raise ValueError("scale als 'a:b' angeben, z. B. '1:2'.") from None
        disp = display.strip().lower()
        return bridge.run(lambda app: drawing.create(app, active_model(app), sheet, sc, first_angle, isometric,
                                                     dimensions, disp, path))
