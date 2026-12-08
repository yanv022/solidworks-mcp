"""Modellier-Bausteine (laufen im COM-Thread). Maße in mm, intern Meter."""
from __future__ import annotations

from typing import Any, Sequence

from .com_bridge import cast
from .helpers import feat_mgr, iter_features, last_feature, sketch_mgr, standard_plane
from .units import mm, rad

Point = tuple[float, float]

END_BLIND, END_THROUGH_ALL, END_MIDPLANE = 0, 1, 6


# swRefPlaneReferenceConstraints_e
PLANE_COINCIDENT, PLANE_DISTANCE, PLANE_ANGLE, PLANE_FLIP = 4, 8, 16, 256

# Achse durch den Ursprung = Schnitt zweier Standardebenen
AXIS_PLANES = {"x": ("front", "top"), "y": ("front", "right"), "z": ("top", "right")}
# Achsen, die in der jeweiligen Standardebene liegen (nur um diese lässt sich die Ebene drehen)
PLANE_AXES = {"front": "xy", "top": "xz", "right": "yz"}


def _last_new_feature(model: Any, before: str) -> Any:
    feat = last_feature(model)
    if feat is None or feat.Name == before:
        return None
    return feat


def _hide(model: Any, feat: Any) -> None:
    """Hilfsachsen und -ebenen ausblenden, damit sie Bilder nicht stören."""
    model.ClearSelection2(True)
    if feat.Select2(False, 0):
        model.BlankRefGeom()
    model.ClearSelection2(True)


def make_plane(model: Any, plane: str, offset: float = 0.0, angle_deg: float = 0.0, axis: str | None = None) -> Any:
    """Standardebene oder daraus abgeleitete Referenzebene: erst um eine Ursprungsachse gedreht, dann entlang ihrer
    Normalen verschoben (mm). Gibt das Ebenen-Feature zurück."""
    key = plane.strip().lower()
    key = {"vorne": "front", "oben": "top", "rechts": "right"}.get(key, key)
    base = standard_plane(model, key)
    if not angle_deg and not offset:
        return base
    fm = feat_mgr(model)
    result = base
    if angle_deg:
        ax = (axis or "").strip().lower()
        if ax not in PLANE_AXES.get(key, ""):
            raise ValueError(f"Zum Drehen der Ebene {key} axis angeben: eine von {', '.join(PLANE_AXES[key])} "
                             "(die Achse muss in der Ebene liegen).")
        before = last_feature(model).Name
        model.ClearSelection2(True)
        p1, p2 = AXIS_PLANES[ax]
        standard_plane(model, p1).Select2(False, 0)
        standard_plane(model, p2).Select2(True, 0)
        model.InsertAxis2(True)
        axis_feat = _last_new_feature(model, before)
        if axis_feat is None:
            raise RuntimeError(f"Hilfsachse {ax} konnte nicht erzeugt werden.")
        model.ClearSelection2(True)
        base.Select2(False, 0)
        axis_feat.Select2(True, 1)
        before = axis_feat.Name
        flags = PLANE_ANGLE | (PLANE_FLIP if angle_deg < 0 else 0)
        fm.InsertRefPlane(flags, rad(abs(angle_deg)), PLANE_COINCIDENT, 0.0, 0, 0.0)
        result = _last_new_feature(model, before)
        if result is None:
            raise RuntimeError("Geneigte Ebene konnte nicht erzeugt werden.")
        _hide(model, axis_feat)
    if offset:
        before = last_feature(model).Name
        model.ClearSelection2(True)
        result.Select2(False, 0)
        flags = PLANE_DISTANCE | (PLANE_FLIP if offset < 0 else 0)
        fm.InsertRefPlane(flags, mm(abs(offset)), 0, 0.0, 0, 0.0)
        new = _last_new_feature(model, before)
        if new is None:
            raise RuntimeError("Versetzte Ebene konnte nicht erzeugt werden.")
        if result is not base:
            _hide(model, result)
        result = new
    _hide(model, result)
    return result


def sketch_frame(model: Any) -> dict:
    """Lage der offenen Skizze im Modell (mm): Ursprung, lokale x-/y-Achse und Normale."""
    sketch = sketch_mgr(model).ActiveSketch
    data = list(cast(sketch.ModelToSketchTransform, "IMathTransform").Inverse().ArrayData)
    rnd = lambda v: [round(c, 4) for c in v]  # noqa: E731
    return {"ursprung_mm": rnd([c * 1000.0 for c in data[9:12]]), "x_achse": rnd(data[0:3]),
            "y_achse": rnd(data[3:6]), "normale": rnd(data[6:9])}


def begin_sketch(model: Any, plane: str, offset: float = 0.0, angle_deg: float = 0.0,
                 axis: str | None = None) -> dict:
    sm = sketch_mgr(model)
    if sm.ActiveSketch is not None:
        raise RuntimeError("Es ist bereits eine Skizze offen. Erst sketch_end aufrufen.")
    target = make_plane(model, plane, offset, angle_deg, axis)
    model.ClearSelection2(True)
    if not target.Select2(False, 0):
        raise RuntimeError(f"Ebene {plane} konnte nicht gewählt werden.")
    sm.InsertSketch(True)
    sm.AddToDB = True  # keine Fang-/Auto-Relationen: Geometrie exakt wie vorgegeben
    return sketch_frame(model)


def begin_sketch_on_face(model: Any, point: Sequence[float]) -> dict:
    """Skizze auf der ebenen Modellfläche, auf der point (x, y, z in mm) liegt."""
    from .features import sketch_on_face
    sm = sketch_mgr(model)
    if sm.ActiveSketch is not None:
        raise RuntimeError("Es ist bereits eine Skizze offen. Erst sketch_end aufrufen.")
    sketch_on_face(model, point)
    sm.InsertSketch(True)
    if sm.ActiveSketch is None:
        model.ClearSelection2(True)
        raise RuntimeError("Auf dieser Fläche lässt sich keine Skizze öffnen (ist sie eben?).")
    sm.AddToDB = True
    return sketch_frame(model)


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


def polyline(model: Any, pts: Sequence[Point], closed: bool = True) -> list[Any]:
    """Linienzug; gibt die Skizzensegmente zurück (für Bemaßungen)."""
    sm = sketch_mgr(model)
    n = len(pts)
    count = n if closed else n - 1
    segs = []
    for i in range(count):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
        segs.append(sm.CreateLine(mm(x1), mm(y1), 0.0, mm(x2), mm(y2), 0.0))
    return segs


def rectangle(model: Any, x0: float, y0: float, x1: float, y1: float) -> list[Any]:
    return polyline(model, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def circle(model: Any, cx: float, cy: float, radius: float) -> Any:
    return sketch_mgr(model).CreateCircleByRadius(mm(cx), mm(cy), 0.0, mm(radius))


# --- Skizzenbemaßung --------------------------------------------------------------------------------------------------

INPUT_DIM_ON_CREATE = 10  # swInputDimValOnCreate: sonst öffnet AddDimension2 einen Eingabedialog und blockiert


def _sketch_to_model(model: Any, x: float, y: float) -> tuple[float, float, float]:
    """Skizzenpunkt (mm) -> Modellkoordinaten (m), für die Position des Maßtexts."""
    f = sketch_frame(model)
    o, ax, ay = f["ursprung_mm"], f["x_achse"], f["y_achse"]
    return tuple(mm(o[i] + x * ax[i] + y * ay[i]) for i in range(3))


def hv_relations(model: Any, lines: Sequence[tuple[Any, Point, Point]]) -> int:
    """Waagrecht-/Senkrecht-Beziehungen für achsparallele Linien, damit sie beim Ändern einer Bemaßung nicht kippen."""
    sm = sketch_mgr(model)
    add_db = sm.AddToDB
    sm.AddToDB = False
    count = 0
    try:
        for seg, (x1, y1), (x2, y2) in lines:
            if seg is None:
                continue
            kind = "sgHORIZONTAL2D" if abs(y1 - y2) < 1e-9 else "sgVERTICAL2D" if abs(x1 - x2) < 1e-9 else None
            if kind is None:
                continue
            model.ClearSelection2(True)
            if cast(seg, "ISketchSegment").Select4(False, None):
                model.SketchAddConstraints(kind)
                count += 1
    finally:
        model.ClearSelection2(True)
        sm.AddToDB = add_db
    return count


def dimension(app: Any, model: Any, items: Sequence[tuple[Any, float, float]]) -> int:
    """Bemaßt Skizzensegmente: items = [(segment, text_x, text_y), ...] mit Textposition in Skizzen-mm.
    Linien bekommen ihre Länge, Kreise den Durchmesser, Bögen den Radius. Gibt die Zahl der Maße zurück."""
    old = app.GetUserPreferenceToggle(INPUT_DIM_ON_CREATE)
    app.SetUserPreferenceToggle(INPUT_DIM_ON_CREATE, False)
    sm = sketch_mgr(model)
    add_db = sm.AddToDB
    sm.AddToDB = False
    count = 0
    try:
        for seg, tx, ty in items:
            if seg is None:
                continue
            model.ClearSelection2(True)
            if not cast(seg, "ISketchSegment").Select4(False, None):
                continue
            if model.AddDimension2(*_sketch_to_model(model, tx, ty)) is not None:
                count += 1
    finally:
        model.ClearSelection2(True)
        sm.AddToDB = add_db
        app.SetUserPreferenceToggle(INPUT_DIM_ON_CREATE, old)
    return count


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


def revolve(model: Any, angle_deg: float, *, reverse: bool = False, cut: bool = False, merge: bool = True) -> str:
    """Rotiert die ausgewählte Skizze um ihre (einzige) Mittellinie: Aufsatz oder (cut=True) Schnitt."""
    feat = cast(feat_mgr(model).FeatureRevolve2(
        True, True, False, cut, reverse, False, 0, 0, rad(angle_deg), 0.0,
        False, False, 0.0, 0.0, 0, 0.0, 0.0, merge, True, True), "IFeature")
    if feat is None:
        raise RuntimeError("Rotation fehlgeschlagen: Die Skizze braucht genau eine Mittellinie und geschlossene "
                           "Profile, die ganz auf einer Seite der Mittellinie liegen.")
    model.ClearSelection2(True)
    return feat.Name


def arc(model: Any, cx: float, cy: float, x0: float, y0: float, x1: float, y1: float, clockwise: bool = False) -> Any:
    """Kreisbogen um (cx, cy) von (x0, y0) nach (x1, y1)."""
    import math
    r0, r1 = math.hypot(x0 - cx, y0 - cy), math.hypot(x1 - cx, y1 - cy)
    if r0 < 1e-6 or abs(r0 - r1) > 1e-3 * max(r0, 1.0):
        raise ValueError(f"Start- und Endpunkt müssen gleich weit vom Mittelpunkt liegen (r={r0:.3f} bzw. {r1:.3f} mm).")
    seg = sketch_mgr(model).CreateArc(mm(cx), mm(cy), 0.0, mm(x0), mm(y0), 0.0, mm(x1), mm(y1), 0.0,
                                      -1 if clockwise else 1)
    if seg is None:
        raise RuntimeError("Bogen konnte nicht erzeugt werden.")
    return seg


def color_values(red: float, green: float, blue: float, glossy: float) -> list[float]:
    """MaterialPropertyValues: R, G, B, Ambient, Diffuse, Specular, Shininess, Transparency, Emission."""
    return [float(red), float(green), float(blue), 1.0, 1.0, float(glossy), 0.3, 0.0, 0.0]


def color_feature(model: Any, name: str, values: list[float]) -> int:
    """Färbt die Flächen, die ein Feature erzeugt hat (z. B. 'Aufsatz-Linear austragen3'). Gibt deren Anzahl zurück.
    Über die Flächen statt IFeature.SetMaterialPropertyValues2: das liefert nichts zurück und ließ sich nicht prüfen."""
    import pythoncom
    from win32com.client import VARIANT
    feat = next((f for f in iter_features(model) if f.Name == name), None)
    if feat is None:
        raise ValueError(f"Feature '{name}' nicht gefunden (Namen siehe get_feature_tree).")
    faces = feat.GetFaces() or ()
    if not faces:
        raise ValueError(f"Feature '{name}' hat keine Flächen (Skizzen und Ebenen lassen sich nicht färben).")
    arr = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, values)
    for face in faces:
        cast(face, "IFace2").MaterialPropertyValues = arr
    return len(faces)


def sketch_polygons(model: Any, plane: str, polygons: Sequence[Sequence[Point]]) -> str:
    """Eine Skizze mit mehreren geschlossenen Polygonen anlegen und schließen."""
    begin_sketch(model, plane)
    for pts in polygons:
        polyline(model, pts, closed=True)
    return end_sketch(model)
