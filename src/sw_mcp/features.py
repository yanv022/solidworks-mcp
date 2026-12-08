"""Bausteine für Features auf bestehender Geometrie (laufen im COM-Thread): löschen, Verrundung, Fase, Spiegeln,
Muster, Wandung, Material. Maße in mm, Winkel in Grad."""
from __future__ import annotations

import glob
import os
import re
from typing import Any, Sequence

from .com_bridge import cast
from .helpers import ext, feat_mgr, iter_features, last_feature, standard_plane
from .units import mm, rad

Point3 = Sequence[float]

# swDeleteSelectionOptions_e
DELETE_CHILDREN, DELETE_ABSORBED = 1, 2
# swFeatureFilletOptions_e
FILLET_PROPAGATE, FILLET_UNIFORM = 1, 2
# swChamferType_e / swFeatureChamferOption_e
CHAMFER_ANGLE_DISTANCE, CHAMFER_TANGENT_PROPAGATION = 1, 4
# Selektionsmarken, die SolidWorks für die jeweiligen Felder erwartet
MARK_PATTERN_DIR1, MARK_PATTERN_DIR2, MARK_PATTERN_FEATURES = 1, 2, 4
MARK_MIRROR_FEATURES, MARK_MIRROR_PLANE = 1, 2


def find_feature(model: Any, name: str) -> Any:
    feat = next((f for f in iter_features(model) if f.Name == name), None)
    if feat is None:
        raise ValueError(f"Feature '{name}' nicht gefunden (Namen siehe get_feature_tree).")
    return feat


def _select_data(model: Any, mark: int) -> Any:
    sd = cast(model.SelectionManager, "ISelectionMgr").CreateSelectData()
    sd.Mark = mark
    return sd


def delete_feature(model: Any, name: str, with_children: bool = True) -> str:
    """Löscht ein Feature samt verbrauchter Skizze (und abhängigen Features, wenn with_children)."""
    feat = find_feature(model, name)
    model.ClearSelection2(True)
    if not feat.Select2(False, 0):
        raise RuntimeError(f"'{name}' konnte nicht ausgewählt werden.")
    opts = DELETE_ABSORBED | (DELETE_CHILDREN if with_children else 0)
    if not ext(model).DeleteSelection2(opts):
        raise RuntimeError(f"'{name}' konnte nicht gelöscht werden.")
    model.ClearSelection2(True)
    return f"{name} gelöscht"


def drop_orphan_sketch(model: Any) -> str | None:
    """Nach einem fehlgeschlagenen Austragen/Schnitt: die dafür geschlossene Skizze entfernen, damit keine losen
    Linien im Baum bleiben. Gibt den Namen der entfernten Skizze zurück."""
    feat = last_feature(model)
    if feat is None or feat.GetTypeName2() != "ProfileFeature":
        return None
    name = feat.Name
    try:
        delete_feature(model, name, with_children=False)
    except Exception:  # noqa: BLE001 - Aufräumen darf den eigentlichen Fehler nicht verdecken
        return None
    return name


PICK_TOLERANCE_MM = 0.5


def _entities(model: Any, kind: str) -> list[Any]:
    """Alle Kanten oder Flächen aller Volumenkörper des Teils (unabhängig von der Ansicht)."""
    out: list[Any] = []
    for body in cast(model, "IPartDoc").GetBodies2(0, False) or ():  # 0 = swSolidBody
        b = cast(body, "IBody2")
        items = b.GetEdges() if kind == "EDGE" else b.GetFaces()
        out += [cast(e, "IEdge" if kind == "EDGE" else "IFace2") for e in items or ()]
    return out


def pick(model: Any, kind: str, p: Point3) -> Any:
    """Kante/Fläche, die dem Punkt (mm) am nächsten liegt; muss innerhalb PICK_TOLERANCE_MM liegen.
    Rein geometrisch, also auch für verdeckte Kanten auf der Rückseite."""
    if len(p) != 3:
        raise ValueError("Punkte als [x, y, z] in mm angeben.")
    x, y, z = (mm(v) for v in p)
    best, best_d = None, float("inf")
    for ent in _entities(model, kind):
        q = ent.GetClosestPointOn(x, y, z)
        if not q:
            continue
        d = ((q[0] - x) ** 2 + (q[1] - y) ** 2 + (q[2] - z) ** 2) ** 0.5
        if d < best_d:
            best, best_d = ent, d
    what = {"EDGE": "Kante", "FACE": "Fläche"}[kind]
    if best is None or best_d * 1000 > PICK_TOLERANCE_MM:
        near = f" (nächste {best_d * 1000:.2f} mm entfernt)" if best is not None else ""
        raise ValueError(f"Keine {what} bei ({p[0]}, {p[1]}, {p[2]}) mm{near}. Der Punkt muss genau auf ihr liegen.")
    return best


def _select_point(model: Any, kind: str, p: Point3, mark: int) -> None:
    if not cast(pick(model, kind, p), "IEntity").Select4(True, _select_data(model, mark)):
        raise RuntimeError(f"Auswahl bei {list(p)} fehlgeschlagen.")


def select_edges(model: Any, feature: str | None, points: Sequence[Point3] | None, mark: int = 1) -> int:
    """Kanten auswählen: alle Kanten eines Features und/oder die Kanten, auf denen die Punkte liegen."""
    if not feature and not points:
        raise ValueError("feature oder edge_points angeben.")
    model.ClearSelection2(True)
    count = 0
    if feature:
        sd = _select_data(model, mark)
        for face in find_feature(model, feature).GetFaces() or ():
            for edge in cast(face, "IFace2").GetEdges() or ():
                if cast(edge, "IEntity").Select4(True, sd):
                    count += 1
    for p in points or ():
        _select_point(model, "EDGE", p, mark)
        count += 1
    if not count:
        raise ValueError("Keine Kanten ausgewählt.")
    return count


def _done(model: Any, feat: Any, what: str) -> str:
    model.ClearSelection2(True)
    if feat is None:
        raise RuntimeError(f"{what} fehlgeschlagen (Maß zu groß für die Geometrie oder ungeeignete Auswahl?).")
    return cast(feat, "IFeature").Name


def fillet(model: Any, radius: float, feature: str | None, points: Sequence[Point3] | None) -> str:
    select_edges(model, feature, points)
    feat = feat_mgr(model).FeatureFillet3(FILLET_PROPAGATE | FILLET_UNIFORM, mm(radius), 0.0, 0.0, 0, 0, 0,
                                          None, None, None, None, None, None, None)
    return _done(model, feat, "Verrundung")


def chamfer(model: Any, distance: float, angle_deg: float, feature: str | None, points: Sequence[Point3] | None) -> str:
    select_edges(model, feature, points)
    feat = feat_mgr(model).InsertFeatureChamfer(CHAMFER_TANGENT_PROPAGATION, CHAMFER_ANGLE_DISTANCE, mm(distance),
                                                rad(angle_deg), 0.0, 0.0, 0.0, 0.0)
    return _done(model, feat, "Fase")


def _select_features(model: Any, names: Sequence[str], mark: int, append: bool = True) -> None:
    if not names:
        raise ValueError("Mindestens ein Feature angeben.")
    for name in names:
        if not find_feature(model, name).Select2(append, mark):
            raise RuntimeError(f"'{name}' konnte nicht ausgewählt werden.")


def mirror(model: Any, features: Sequence[str], plane: str) -> str:
    model.ClearSelection2(True)
    _select_features(model, features, MARK_MIRROR_FEATURES)
    if not standard_plane(model, plane).Select2(True, MARK_MIRROR_PLANE):
        raise RuntimeError(f"Ebene {plane} konnte nicht gewählt werden.")
    feat = feat_mgr(model).InsertMirrorFeature2(False, False, False, False, 0)
    return _done(model, feat, "Spiegeln")


def origin_axis(model: Any, axis: str) -> Any:
    """Hilfsachse x/y/z durch den Ursprung (ausgeblendet). Wiederverwendet, falls schon angelegt."""
    from .cad import AXIS_PLANES, _hide, _last_new_feature
    ax = axis.strip().lower()
    if ax not in AXIS_PLANES:
        raise ValueError("Achse muss x, y oder z sein.")
    tag = f"MCP-Achse-{ax.upper()}"
    existing = next((f for f in iter_features(model) if f.Name == tag), None)
    if existing is not None:
        return existing
    before = last_feature(model).Name
    model.ClearSelection2(True)
    p1, p2 = AXIS_PLANES[ax]
    standard_plane(model, p1).Select2(False, 0)
    standard_plane(model, p2).Select2(True, 0)
    model.InsertAxis2(True)
    feat = _last_new_feature(model, before)
    if feat is None:
        raise RuntimeError(f"Achse {ax} konnte nicht erzeugt werden.")
    feat.Name = tag
    _hide(model, feat)
    return feat


def linear_pattern(model: Any, features: Sequence[str], axis: str, count: int, spacing: float,
                   axis2: str | None = None, count2: int = 1, spacing2: float = 0.0) -> str:
    if count < 1 or count2 < 1 or count * count2 < 2:
        raise ValueError("Mindestens zwei Exemplare insgesamt (count, count2 >= 1).")
    dir1 = origin_axis(model, axis)
    dir2 = origin_axis(model, axis2) if axis2 and count2 > 1 else None
    model.ClearSelection2(True)
    dir1.Select2(False, MARK_PATTERN_DIR1)
    if dir2 is not None:
        dir2.Select2(True, MARK_PATTERN_DIR2)
    _select_features(model, features, MARK_PATTERN_FEATURES)
    feat = feat_mgr(model).FeatureLinearPattern5(
        count, mm(abs(spacing)), count2 if dir2 is not None else 1, mm(abs(spacing2)),
        spacing < 0, spacing2 < 0, "", "", False, False, False, False, False, False, False, False, False, False,
        0.0, 0.0, False, False)
    return _done(model, feat, "Lineares Muster")


def circular_pattern(model: Any, features: Sequence[str], axis: str, count: int, total_angle_deg: float = 360.0) -> str:
    if count < 2:
        raise ValueError("count muss mindestens 2 sein.")
    model.ClearSelection2(True)
    origin_axis(model, axis).Select2(False, MARK_PATTERN_DIR1)
    _select_features(model, features, MARK_PATTERN_FEATURES)
    feat = feat_mgr(model).FeatureCircularPattern5(count, rad(abs(total_angle_deg)), total_angle_deg < 0, "", False,
                                                   True, False, False, False, False, 1, 0.0, "", False)
    return _done(model, feat, "Kreismuster")


def shell(model: Any, thickness: float, face_points: Sequence[Point3], outward: bool = False) -> str:
    """Wandung: Körper aushöhlen, die Flächen an face_points werden entfernt (offen)."""
    before = last_feature(model).Name
    model.ClearSelection2(True)
    for p in face_points:
        _select_point(model, "FACE", p, 0)
    model.InsertFeatureShell(mm(thickness), outward)
    feat = last_feature(model)
    model.ClearSelection2(True)
    if feat is None or feat.Name == before:
        raise RuntimeError("Wandung fehlgeschlagen (Wandstärke zu groß oder Fläche nicht getroffen?).")
    return feat.Name


def sketch_on_face(model: Any, point: Point3) -> None:
    """Fläche am Punkt auswählen (für eine Skizze darauf)."""
    model.ClearSelection2(True)
    _select_point(model, "FACE", point, 0)


# --- Material ---------------------------------------------------------------------------------------------------------

def _material_files() -> list[str]:
    roots = [r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang", r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"]
    files: list[str] = []
    for root in roots:
        files += glob.glob(os.path.join(root, "**", "*.sldmat"), recursive=True)
    return sorted(set(files))


def list_materials(search: str = "") -> list[dict]:
    """Materialnamen aus den installierten Materialdatenbanken (*.sldmat)."""
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for path in _material_files():
        db = os.path.splitext(os.path.basename(path))[0]
        try:
            raw = open(path, "rb").read()
            enc = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8"
            text = raw.decode(enc, errors="ignore")
        except OSError:
            continue
        for name in re.findall(r'<material\s+name="([^"]+)"', text):
            key = (db, name)
            if key in seen or (search and search.lower() not in name.lower()):
                continue
            seen.add(key)
            out.append({"datenbank": db, "material": name})
    return out


def set_material(model: Any, name: str, database: str | None = None) -> dict:
    part = cast(model, "IPartDoc")
    dbs = [database] if database else []
    dbs += [m["datenbank"] for m in list_materials(name) if m["material"] == name and m["datenbank"] not in dbs]
    dbs += [d for d in ("SOLIDWORKS Materials", "solidworks materials") if d not in dbs]
    for db in dbs:
        part.SetMaterialPropertyName2("", db, name)
        current = part.GetMaterialPropertyName2("", "")
        got = current[0] if isinstance(current, (tuple, list)) else current
        if got == name:
            return {"material": name, "datenbank": db}
    raise ValueError(f"Material '{name}' nicht gefunden. Namen mit list_materials suchen (genaue Schreibweise).")
