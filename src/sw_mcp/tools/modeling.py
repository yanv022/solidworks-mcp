"""Allgemeine Modellier-Tools: Skizzen, Austragen, Schnitt."""
from __future__ import annotations

from typing import Any, Callable

from mcp.server.fastmcp import FastMCP

from .. import cad, features
from ..com_bridge import bridge
from ..helpers import active_model


def _feature_job(make: Callable[[Any], str]) -> Callable[[Any], str]:
    """Austragen/Schnitt/Rotation ausführen; schlägt es fehl, wird die dafür geschlossene Skizze wieder entfernt,
    damit keine losen Skizzen im Baum bleiben."""

    def job(app: Any) -> str:
        model = active_model(app)
        try:
            return make(model)
        except Exception as exc:
            dropped = features.drop_orphan_sketch(model)
            if dropped:
                raise RuntimeError(f"{exc} Die Skizze {dropped} wurde entfernt; bitte neu zeichnen.") from exc
            raise

    return job


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def sketch_begin(plane: str = "front", offset_mm: float = 0.0, angle_deg: float = 0.0,
                     axis: str | None = None, face_point: list[float] | None = None) -> dict:
        """Öffnet eine Skizze. plane: front (XY), top (XZ) oder right (YZ), alle durch den Ursprung.
        angle_deg dreht die Ebene vorher um eine Ursprungsachse, die in ihr liegt (axis: x/y für front, x/z für top,
        y/z für right), z. B. für geneigte Platten. offset_mm verschiebt die Ebene danach entlang ihrer Normalen
        (negativ = andere Seite), z. B. für ein Relief auf nur einer Seite eines Körpers.
        Antwort: Lage der Skizze im Modell (Ursprung in mm, lokale x-/y-Achse, Normale). Skizzenkoordinaten (x, y)
        beziehen sich auf diese lokalen Achsen; Austragen läuft entlang der Normalen.
        face_point=[x, y, z] (mm, genau auf einer ebenen Modellfläche) skizziert stattdessen auf dieser Fläche, z. B.
        für einen Zapfen oben auf einem Block; plane/offset/angle werden dann ignoriert. Die Normale zeigt aus dem
        Material heraus, extrude_boss wächst also nach außen."""

        def job(app: Any) -> dict:
            model = active_model(app)
            if face_point is not None:
                frame = cad.begin_sketch_on_face(model, face_point)
            else:
                frame = cad.begin_sketch(model, plane, offset_mm, angle_deg, axis)
            return {"skizze": "geöffnet", **frame}

        return bridge.run(job)

    @mcp.tool()
    def sketch_add_centerline(x0: float, y0: float, x1: float, y1: float) -> str:
        """Mittellinie (Drehachse) in der offenen Skizze, für revolve_boss/revolve_cut. Genau eine pro Skizze."""

        def job(app: Any) -> str:
            cad.centerline(active_model(app), x0, y0, x1, y1)
            return "Mittellinie"

        return bridge.run(job)

    @mcp.tool()
    def sketch_add_arc(cx: float, cy: float, x0: float, y0: float, x1: float, y1: float,
                       clockwise: bool = False, dimension: bool = True) -> str:
        """Kreisbogen in der offenen Skizze: Mittelpunkt (cx, cy), von (x0, y0) nach (x1, y1), gegen den
        Uhrzeigersinn (clockwise=False) oder im Uhrzeigersinn. Beide Punkte gleich weit vom Mittelpunkt.
        dimension=True bemaßt den Radius.
        Beispiel Kugel r=20 um (0, 50): Bogen cx=0, cy=50 von (0, 30) nach (0, 70), dazu Linie (0,30)-(0,70)
        und Mittellinie auf x=0, dann revolve_boss."""

        def job(app: Any) -> str:
            model = active_model(app)
            seg = cad.arc(model, cx, cy, x0, y0, x1, y1, clockwise)
            if not dimension:
                return "Bogen"
            mx, my = (x0 + x1) / 2 - cx, (y0 + y1) / 2 - cy
            d = max((mx * mx + my * my) ** 0.5, 1e-9)
            r = ((x0 - cx) ** 2 + (y0 - cy) ** 2) ** 0.5
            sign = -1 if clockwise else 1
            n = cad.dimension(app, model, [(seg, cx + mx / d * r * 1.3 * sign, cy + my / d * r * 1.3 * sign)])
            return f"Bogen, {n} Maß"

        return bridge.run(job)

    @mcp.tool()
    def sketch_add_polyline(points: list[list[float]], closed: bool = True, dimension: bool = False) -> str:
        """Linienzug in der offenen Skizze. points = [[x,y], ...] in mm. dimension=True bemaßt jede Linie mit ihrer
        Länge (für Zeichnungen und set_dimension) und hält waagrechte/senkrechte Linien in ihrer Richtung."""

        def job(app: Any) -> str:
            if len(points) < 2 or any(len(p) != 2 for p in points):
                raise ValueError("points braucht mindestens zwei [x, y]-Paare.")
            model = active_model(app)
            pts = [(p[0], p[1]) for p in points]
            segs = cad.polyline(model, pts, closed)
            if not dimension:
                return f"{len(segs)} Linien"
            cad.hv_relations(model, [(seg, pts[i], pts[(i + 1) % len(pts)]) for i, seg in enumerate(segs)])
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            items = []
            for i, seg in enumerate(segs):
                (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % len(pts)]
                mx, my = (x1 + x2) / 2, (y1 + y2) / 2
                # Maßtext etwas außerhalb der Linienmitte (vom Schwerpunkt weg)
                dx, dy = mx - cx, my - cy
                d = max((dx * dx + dy * dy) ** 0.5, 1e-9)
                off = 0.15 * max(abs(x2 - x1), abs(y2 - y1), 10.0)
                items.append((seg, mx + dx / d * off, my + dy / d * off))
            n = cad.dimension(app, model, items)
            return f"{len(segs)} Linien, {n} Maße"

        return bridge.run(job)

    @mcp.tool()
    def sketch_add_rectangle(x0: float, y0: float, x1: float, y1: float, dimension: bool = True) -> str:
        """Rechteck (Eckpunkte in mm) in der offenen Skizze. dimension=True bemaßt Breite und Höhe (erscheinen in
        Zeichnungen, änderbar mit set_dimension)."""

        def job(app: Any) -> str:
            model = active_model(app)
            segs = cad.rectangle(model, x0, y0, x1, y1)
            if not dimension:
                return "Rechteck"
            corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            cad.hv_relations(model, [(seg, corners[i], corners[(i + 1) % 4]) for i, seg in enumerate(segs)])
            lo_y, hi_x = min(y0, y1), max(x0, x1)
            gap = 0.12 * max(abs(x1 - x0), abs(y1 - y0), 10.0)
            # segs: unten (x0,y0)-(x1,y0), rechts (x1,y0)-(x1,y1)
            n = cad.dimension(app, model, [(segs[0], (x0 + x1) / 2, lo_y - gap), (segs[1], hi_x + gap, (y0 + y1) / 2)])
            return f"Rechteck, {n} Maße"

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
                       glossy: float = 0.15, feature: str | None = None) -> str:
        """Färbt ein (red/green/blue 0..1, z. B. RAL7030-Grau ≈ 0.58/0.60/0.58) und stellt die Ansicht auf
        schattiert, mit oder ohne schwarze Kanten (show_edges). glossy 0..1 = Glanz.
        Ohne feature: das ganze Teil. Mit feature (Name aus extrude_boss/revolve_boss oder get_feature_tree): nur die
        Flächen dieses Features, z. B. eine orange Frontplatte auf einem weißen Körper. Erst das ganze Teil färben,
        dann einzelne Features."""

        def job(app: Any) -> str:
            model = active_model(app)
            import pythoncom
            from win32com.client import VARIANT
            values = cad.color_values(red, green, blue, glossy)
            done = "Farbe und Darstellung gesetzt"
            if feature:
                done = f"{cad.color_feature(model, feature, values)} Flächen von {feature} gefärbt"
            else:
                model.MaterialPropertyValues = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, values)
            view = model.ActiveView
            if view is not None:
                view.DisplayMode = 5 if show_edges else 4  # swViewDisplayMode_ShadedWithEdges / _Shaded
            model.GraphicsRedraw2()
            return done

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
    def sketch_add_circle(cx: float, cy: float, radius: float, dimension: bool = True) -> str:
        """Kreis (Mittelpunkt und Radius in mm) in der offenen Skizze. dimension=True bemaßt den Durchmesser."""

        def job(app: Any) -> str:
            model = active_model(app)
            seg = cad.circle(model, cx, cy, radius)
            if not dimension:
                return "Kreis"
            n = cad.dimension(app, model, [(seg, cx + radius * 1.4, cy + radius * 1.4)])
            return f"Kreis, {n} Maß"

        return bridge.run(job)

    @mcp.tool()
    def sketch_end() -> str:
        """Schließt die offene Skizze und wählt sie für Austragen/Schnitt aus. Gibt den Skizzennamen zurück."""
        return bridge.run(lambda app: cad.end_sketch(active_model(app)))

    @mcp.tool()
    def extrude_boss(depth_mm: float, midplane: bool = False, flip: bool = False, merge: bool = True) -> str:
        """Linear austragen (Material hinzufügen) mit der zuletzt geschlossenen Skizze.
        midplane=True trägt symmetrisch zur Skizzenebene aus, merge=False erzeugt einen separaten Körper."""
        return bridge.run(_feature_job(
            lambda model: cad.extrude(model, depth_mm, midplane=midplane, flip=flip, merge=merge)))

    @mcp.tool()
    def revolve_boss(angle_deg: float = 360.0, reverse: bool = False, merge: bool = True) -> str:
        """Rotations-Aufsatz mit der zuletzt geschlossenen Skizze um ihre Mittellinie (sketch_add_centerline).
        Für Kugeln, Kuppeln, Räder, Wellen. Profile geschlossen und ganz auf einer Seite der Mittellinie.
        merge=False erzeugt einen separaten Körper."""
        return bridge.run(_feature_job(lambda model: cad.revolve(model, angle_deg, reverse=reverse, merge=merge)))

    @mcp.tool()
    def revolve_cut(angle_deg: float = 360.0, reverse: bool = False) -> str:
        """Rotations-Schnitt mit der zuletzt geschlossenen Skizze um ihre Mittellinie, z. B. Rillen, Einstiche,
        Hohlkugeln."""
        return bridge.run(_feature_job(lambda model: cad.revolve(model, angle_deg, reverse=reverse, cut=True)))

    @mcp.tool()
    def extrude_cut(depth_mm: float | None = None, through_all: bool = False, midplane: bool = False,
                    flip: bool = False) -> str:
        """Linear ausschneiden mit der zuletzt geschlossenen Skizze: entweder depth_mm oder through_all=True (beidseitig)."""

        if not through_all and depth_mm is None:
            raise ValueError("depth_mm oder through_all angeben.")

        def make(model: Any) -> str:
            if through_all:
                return cad.cut_through_all(model)
            return cad.cut_blind(model, depth_mm, midplane=midplane, flip=flip)

        return bridge.run(_feature_job(make))
