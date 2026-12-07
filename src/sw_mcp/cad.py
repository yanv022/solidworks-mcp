"""Modellier-Bausteine (laufen im COM-Thread). Maße in mm, intern Meter."""
from __future__ import annotations

from typing import Any, Sequence

from .com_bridge import cast
from .helpers import feat_mgr, last_feature, sketch_mgr, standard_plane
from .units import mm, rad

Point = tuple[float, float]

END_BLIND, END_THROUGH_ALL, END_MIDPLANE = 0, 1, 6


def begin_sketch(model: Any, plane: str) -> None:
    sm = sketch_mgr(model)
    if sm.ActiveSketch is not None:
        raise RuntimeError("Es ist bereits eine Skizze offen. Erst sketch_end aufrufen.")
    model.ClearSelection2(True)
    if not standard_plane(model, plane).Select2(False, 0):
        raise RuntimeError(f"Ebene {plane} konnte nicht gewählt werden.")
    sm.InsertSketch(True)
    sm.AddToDB = True  # keine Fang-/Auto-Relationen: Geometrie exakt wie vorgegeben


def end_sketch(model: Any) -> str:
    """Schließt die Skizze, wählt sie aus und gibt ihren Namen zurück."""
    sm = sketch_mgr(model)
    if sm.ActiveSketch is None:
        raise RuntimeError("Keine Skizze offen.")
    sm.AddToDB = False
    sm.InsertSketch(True)
    feat = last_feature(model)
    model.ClearSelection2(True)
    feat.Select2(False, 0)
    return feat.Name


def polyline(model: Any, pts: Sequence[Point], closed: bool = True) -> int:
    sm = sketch_mgr(model)
    n = len(pts)
    count = n if closed else n - 1
    for i in range(count):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
        sm.CreateLine(mm(x1), mm(y1), 0.0, mm(x2), mm(y2), 0.0)
    return count


def rectangle(model: Any, x0: float, y0: float, x1: float, y1: float) -> None:
    polyline(model, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def circle(model: Any, cx: float, cy: float, radius: float) -> None:
    sketch_mgr(model).CreateCircleByRadius(mm(cx), mm(cy), 0.0, mm(radius))


def centerline(model: Any, x0: float, y0: float, x1: float, y1: float) -> None:
    sketch_mgr(model).CreateCenterLine(mm(x0), mm(y0), 0.0, mm(x1), mm(y1), 0.0)


def extrude(model: Any, depth: float, *, midplane: bool = False, flip: bool = False,
            merge: bool = True) -> str:
    """Linear austragen der ausgewählten Skizze."""
    end = END_MIDPLANE if midplane else END_BLIND
    # FeatureExtrusion3(Sd, Flip, Dir, ...): Flip dreht nur die Schnittseite (bei Aufsatz ohne Wirkung), Dir kehrt die Richtung um.
    feat = cast(feat_mgr(model).FeatureExtrusion3(
        True, False, flip, end, END_BLIND, mm(depth), 0.0,
        False, False, False, False, 0.0, 0.0,
        False, False, False, False,
        merge, True, True, 0, 0.0, False), "IFeature")
    if feat is None:
        raise RuntimeError("Austragen fehlgeschlagen (Skizze geschlossen und ausgewählt?).")
    model.ClearSelection2(True)
    return feat.Name


def cut_through_all(model: Any, *, both: bool = True) -> str:
    """Schnitt durch alles (beidseitig) mit der ausgewählten Skizze."""
    feat = cast(feat_mgr(model).FeatureCut4(
        not both, False, False, END_THROUGH_ALL, END_THROUGH_ALL, 0.0, 0.0,
        False, False, False, False, 0.0, 0.0,
        False, False, False, False,
        False, True, True, True, True, False, 0, 0.0, False, False), "IFeature")
    if feat is None:
        raise RuntimeError("Schnitt fehlgeschlagen (liegt die Skizze im Material?).")
    model.ClearSelection2(True)
    return feat.Name


def cut_blind(model: Any, depth: float, *, midplane: bool = False, flip: bool = False) -> str:
    end = END_MIDPLANE if midplane else END_BLIND
    # FeatureCut4(Sd, Flip, Dir, ...): Flip würde die Schnittseite (außen statt innen) drehen, Dir kehrt die Richtung um.
    feat = cast(feat_mgr(model).FeatureCut4(
        True, False, flip, end, END_BLIND, mm(depth), 0.0,
        False, False, False, False, 0.0, 0.0,
        False, False, False, False,
        False, True, True, True, True, False, 0, 0.0, False, False), "IFeature")
    if feat is None:
        raise RuntimeError("Schnitt fehlgeschlagen.")
    model.ClearSelection2(True)
    return feat.Name


def revolve(model: Any, angle_deg: float, *, reverse: bool = False) -> str:
    """Rotiert die ausgewählte Skizze um ihre (einzige) Mittellinie."""
    feat = cast(feat_mgr(model).FeatureRevolve2(
        True, True, False, False, reverse, False, 0, 0, rad(angle_deg), 0.0,
        False, False, 0.0, 0.0, 0, 0.0, 0.0, True, True, True), "IFeature")
    if feat is None:
        raise RuntimeError("Rotation fehlgeschlagen (Mittellinie in der Skizze vorhanden?).")
    model.ClearSelection2(True)
    return feat.Name


def sketch_polygons(model: Any, plane: str, polygons: Sequence[Sequence[Point]]) -> str:
    """Eine Skizze mit mehreren geschlossenen Polygonen anlegen und schließen."""
    begin_sketch(model, plane)
    for pts in polygons:
        polyline(model, pts, closed=True)
    return end_sketch(model)
