"""Allgemeine Modellier-Tools: Skizzen, Austragen, Schnitt."""
from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from .. import cad
from ..com_bridge import bridge
from ..helpers import active_model


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def sketch_begin(plane: str = "front") -> str:
        """Öffnet eine Skizze auf einer Standardebene (front, top, right). Maße in mm, Ursprung = (0,0)."""

        def job(app: Any) -> str:
            cad.begin_sketch(active_model(app), plane)
            return f"Skizze auf {plane} geöffnet"

        return bridge.run(job)

    @mcp.tool()
    def sketch_add_polyline(points: list[list[float]], closed: bool = True) -> str:
        """Linienzug in der offenen Skizze. points = [[x,y], ...] in mm."""

        def job(app: Any) -> str:
            if len(points) < 2 or any(len(p) != 2 for p in points):
                raise ValueError("points braucht mindestens zwei [x, y]-Paare.")
            n = cad.polyline(active_model(app), [(p[0], p[1]) for p in points], closed)
            return f"{n} Linien"

        return bridge.run(job)

    @mcp.tool()
    def sketch_add_rectangle(x0: float, y0: float, x1: float, y1: float) -> str:
        """Rechteck (Eckpunkte in mm) in der offenen Skizze."""

        def job(app: Any) -> str:
            cad.rectangle(active_model(app), x0, y0, x1, y1)
            return "Rechteck"

        return bridge.run(job)

    @mcp.tool()
    def sketch_add_rectangle_array(x0: float, y0: float, x1: float, y1: float, count_x: int = 1, count_y: int = 1,
                                   pitch_x: float = 0.0, pitch_y: float = 0.0) -> str:
        """Rechteckfeld in der offenen Skizze: das Rechteck (x0,y0)-(x1,y1) wird count_x-mal im Abstand pitch_x (mm, in x)
        und count_y-mal im Abstand pitch_y (mm, in y) wiederholt. Für Schlitzreihen, z. B. 100 Schlitze in EINEM Aufruf.
        Die Rechtecke dürfen sich nicht überlappen (pitch größer als die Rechteckbreite)."""

        def job(app: Any) -> str:
            if not (1 <= count_x <= 400 and 1 <= count_y <= 400 and count_x * count_y <= 600):
                raise ValueError("count_x und count_y müssen zwischen 1 und 400 liegen (höchstens 600 Rechtecke).")
            if count_x > 1 and abs(pitch_x) <= abs(x1 - x0):
                raise ValueError("pitch_x muss größer als die Rechteckbreite sein, sonst überlappen die Rechtecke.")
            if count_y > 1 and abs(pitch_y) <= abs(y1 - y0):
                raise ValueError("pitch_y muss größer als die Rechteckhöhe sein, sonst überlappen die Rechtecke.")
            model = active_model(app)
            for i in range(count_x):
                for j in range(count_y):
                    dx, dy = i * pitch_x, j * pitch_y
                    cad.rectangle(model, x0 + dx, y0 + dy, x1 + dx, y1 + dy)
            return f"{count_x * count_y} Rechtecke"

        return bridge.run(job)

    @mcp.tool()
    def sketch_add_polyline_array(points: list[list[float]], count_x: int = 1, count_y: int = 1,
                                  pitch_x: float = 0.0, pitch_y: float = 0.0) -> str:
        """Geschlossene Kontur (points = [[x,y], ...] in mm) als Feld wiederholen: count_x-mal im Abstand pitch_x und
        count_y-mal im Abstand pitch_y. Für Schlitze mit Form (z. B. mit Einschnürung) oder Haken, viele Kopien in EINEM Aufruf.
        Die Konturen dürfen sich nicht überlappen."""

        def job(app: Any) -> str:
            if len(points) < 3 or any(len(p) != 2 for p in points):
                raise ValueError("points braucht mindestens drei [x, y]-Paare.")
            if not (1 <= count_x <= 400 and 1 <= count_y <= 400 and count_x * count_y <= 600):
                raise ValueError("count_x und count_y müssen zwischen 1 und 400 liegen (höchstens 600 Kopien).")
            model = active_model(app)
            for i in range(count_x):
                for j in range(count_y):
                    cad.polyline(model, [(p[0] + i * pitch_x, p[1] + j * pitch_y) for p in points], True)
            return f"{count_x * count_y} Konturen"

        return bridge.run(job)

    @mcp.tool()
    def sketch_add_circle_array(cx: float, cy: float, radius: float, count_x: int = 1, count_y: int = 1,
                                pitch_x: float = 0.0, pitch_y: float = 0.0) -> str:
        """Kreisfeld in der offenen Skizze (Bohrungsbild): Kreis (Mittelpunkt, Radius in mm) count_x-mal im Abstand
        pitch_x und count_y-mal im Abstand pitch_y."""

        def job(app: Any) -> str:
            if not (1 <= count_x <= 400 and 1 <= count_y <= 400 and count_x * count_y <= 600):
                raise ValueError("count_x und count_y müssen zwischen 1 und 400 liegen (höchstens 600 Kreise).")
            model = active_model(app)
            for i in range(count_x):
                for j in range(count_y):
                    cad.circle(model, cx + i * pitch_x, cy + j * pitch_y, radius)
            return f"{count_x * count_y} Kreise"

        return bridge.run(job)

    @mcp.tool()
    def set_appearance(red: float = 0.6, green: float = 0.62, blue: float = 0.62, show_edges: bool = False,
                       glossy: float = 0.15) -> str:
        """Färbt das ganze Teil ein (red/green/blue 0..1, z. B. RAL7030-Grau ≈ 0.58/0.60/0.58) und stellt die Ansicht auf
        schattiert, mit oder ohne schwarze Kanten (show_edges). glossy 0..1 = Glanz. Für ein produktfoto-artiges Bild."""

        def job(app: Any) -> str:
            model = active_model(app)
            import pythoncom
            from win32com.client import VARIANT
            values = [float(red), float(green), float(blue), 1.0, 1.0, float(glossy), 0.3, 0.0, 0.0]
            model.MaterialPropertyValues = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, values)
            view = model.ActiveView
            if view is not None:
                view.DisplayMode = 5 if show_edges else 4  # swViewDisplayMode_ShadedWithEdges / _Shaded
            model.GraphicsRedraw2()
            return "Farbe und Darstellung gesetzt"

        return bridge.run(job)

    @mcp.tool()
    def set_camera(view: str = "isometric", yaw_deg: float = 0.0, pitch_deg: float = 0.0, perspective: bool = True,
                   margin: float = 0.85) -> str:
        """Stellt die Kamera ein: Standardansicht (front, back, left, right, top, bottom, isometric), danach drehen um
        yaw_deg (waagerecht) und pitch_deg (positiv = steiler von oben, negativ = flacher), optional Perspektive, dann
        einpassen mit Rand (margin < 1 = mehr Rand). Für ein produktfoto-artiges Bild, z. B. isometric, pitch -12."""
        ids = {"front": 1, "back": 2, "left": 3, "right": 4, "top": 5, "bottom": 6, "isometric": 7}

        def job(app: Any) -> str:
            import math
            if view not in ids:
                raise ValueError(f"view muss eines von {', '.join(ids)} sein.")
            model = active_model(app)
            model.ShowNamedView2("", ids[view])
            mv = model.ActiveView
            if mv is None:
                raise RuntimeError("Keine aktive Ansicht.")
            mv.DisplayMode = 10 if perspective else 11  # swViewDisplayMode_PerspectiveOn / _Off
            if yaw_deg or pitch_deg:
                mv.RotateAboutCenter(math.radians(yaw_deg), math.radians(pitch_deg))
            model.ClearSelection2(True)  # sonst bleibt die letzte Skizze blau markiert im Bild
            model.ViewZoomtofit2()
            mv.ZoomByFactor(margin)
            # Fenster sofort neu zeichnen: ohne das zeigt SolidWorks die neue Ansicht teils erst nach einer Mausbewegung
            for redraw in (lambda: model.GraphicsRedraw2(), lambda: model.WindowRedraw(), lambda: mv.GraphicsRedraw(None)):
                try:
                    redraw()
                except Exception:
                    pass
            return "Kamera gesetzt"

        return bridge.run(job)

    @mcp.tool()
    def sketch_add_circle(cx: float, cy: float, radius: float) -> str:
        """Kreis (Mittelpunkt und Radius in mm) in der offenen Skizze."""

        def job(app: Any) -> str:
            cad.circle(active_model(app), cx, cy, radius)
            return "Kreis"

        return bridge.run(job)

    @mcp.tool()
    def sketch_end() -> str:
        """Schließt die offene Skizze und wählt sie für Austragen/Schnitt aus. Gibt den Skizzennamen zurück."""
        return bridge.run(lambda app: cad.end_sketch(active_model(app)))

    @mcp.tool()
    def extrude_boss(depth_mm: float, midplane: bool = False, flip: bool = False, merge: bool = True) -> str:
        """Linear austragen (Material hinzufügen) mit der zuletzt geschlossenen Skizze.
        midplane=True trägt symmetrisch zur Skizzenebene aus, merge=False erzeugt einen separaten Körper."""
        return bridge.run(
            lambda app: cad.extrude(active_model(app), depth_mm, midplane=midplane, flip=flip, merge=merge))

    @mcp.tool()
    def extrude_cut(depth_mm: float | None = None, through_all: bool = False, midplane: bool = False,
                    flip: bool = False) -> str:
        """Linear ausschneiden mit der zuletzt geschlossenen Skizze: entweder depth_mm oder through_all=True (beidseitig)."""

        def job(app: Any) -> str:
            model = active_model(app)
            if through_all:
                return cad.cut_through_all(model)
            if depth_mm is None:
                raise ValueError("depth_mm oder through_all angeben.")
            return cad.cut_blind(model, depth_mm, midplane=midplane, flip=flip)

        return bridge.run(job)
