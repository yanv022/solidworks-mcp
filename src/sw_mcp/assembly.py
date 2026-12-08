"""Baugruppen (laufen im COM-Thread): Komponenten einfügen, auflisten, verschieben, fixieren, löschen; Verknüpfungen.
Längen in mm, Winkel in Grad, Punkte in Baugruppenkoordinaten."""
from __future__ import annotations

import os
from typing import Any, Sequence

import pythoncom
from win32com.client import VARIANT

from .com_bridge import cast
from .helpers import PLANES, ext, standard_plane
from .units import mm, rad

DOC_PART, DOC_ASSEMBLY = 1, 2
MATE_TYPES = {"coincident": 0, "concentric": 1, "perpendicular": 2, "parallel": 3, "tangent": 4, "distance": 5,
              "angle": 6, "lock": 16}
ALIGN = {"closest": 2, "aligned": 0, "anti_aligned": 1}
MATE_ERRORS = {2: "Verknüpfungstyp passt nicht zur Auswahl", 3: "Ausrichtung nicht möglich",
               4: "Auswahl passt nicht (z. B. concentric braucht zylindrische Flächen)",
               5: "Baugruppe wäre überbestimmt (widerspricht vorhandenen Verknüpfungen)"}
PICK_TOLERANCE_MM = 0.5


def assembly_doc(model: Any) -> Any:
    if model.GetType() != DOC_ASSEMBLY:
        raise RuntimeError("Das aktive Dokument ist keine Baugruppe. Erst new_assembly oder eine .sldasm öffnen.")
    return cast(model, "IAssemblyDoc")


def components(model: Any) -> list[Any]:
    return [cast(c, "IComponent2") for c in assembly_doc(model).GetComponents(True) or ()]


def find_component(model: Any, name: str) -> Any:
    comps = components(model)
    for c in comps:
        if c.Name2 == name:
            return c
    raise ValueError(f"Komponente '{name}' nicht gefunden. Vorhanden: {', '.join(c.Name2 for c in comps) or 'keine'}.")


def _origin_mm(comp: Any) -> list[float]:
    t = comp.Transform2
    data = cast(t, "IMathTransform").ArrayData if t is not None else None
    return [round(v * 1000, 3) for v in data[9:12]] if data else [0.0, 0.0, 0.0]


def _z_axis(comp: Any) -> list[float]:
    """Richtung der lokalen z-Achse der Komponente in der Baugruppe (zeigt, ob sie gedreht/umgedreht ist)."""
    t = comp.Transform2
    data = cast(t, "IMathTransform").ArrayData if t is not None else None
    return [round(v, 4) + 0.0 for v in data[6:9]] if data else [0.0, 0.0, 1.0]


def describe(comp: Any) -> dict:
    return {"name": comp.Name2, "datei": comp.GetPathName(), "fixiert": bool(comp.IsFixed()),
            "ursprung_mm": _origin_mm(comp), "z_achse": _z_axis(comp)}


def list_components(model: Any) -> list[dict]:
    return [describe(c) for c in components(model)]


def insert(app: Any, model: Any, path: str, x: float, y: float, z: float) -> dict:
    asm = assembly_doc(model)
    full = os.path.abspath(path)
    typ = {".sldprt": DOC_PART, ".sldasm": DOC_ASSEMBLY}.get(os.path.splitext(full)[1].lower())
    if typ is None or not os.path.isfile(full):
        raise ValueError(f"{full} ist keine vorhandene .sldprt/.sldasm-Datei (erst save_document).")
    if os.path.normcase(full) == os.path.normcase(model.GetPathName() or ""):
        raise ValueError("Eine Baugruppe kann sich nicht selbst enthalten.")
    title = model.GetTitle()
    # Die Datei muss geladen sein, damit AddComponent sie findet; danach die Baugruppe wieder aktivieren.
    app.OpenDoc6(full, typ, 1, "", 0, 0)
    app.ActivateDoc3(title, False, 0, 0)
    comp = asm.AddComponent5(full, 0, "", False, "", mm(x), mm(y), mm(z))
    if comp is None:
        raise RuntimeError(f"{os.path.basename(full)} konnte nicht eingefügt werden.")
    comp = cast(comp, "IComponent2")
    # AddComponent setzt die Mitte des Hüllquaders auf (x, y, z); gewünscht ist der Teile-Ursprung.
    _set_origin(app, model, comp, x, y, z)
    model.ClearSelection2(True)
    return describe(comp)


def _set_origin(app: Any, model: Any, comp: Any, x: float, y: float, z: float) -> None:
    data = list(cast(comp.Transform2, "IMathTransform").ArrayData)
    data[9:12] = [mm(x), mm(y), mm(z)]
    util = cast(app.GetMathUtility(), "IMathUtility")
    # Ohne explizites VT_R8-Array ignoriert SolidWorks die neue Lage stillschweigend.
    comp.Transform2 = util.CreateTransform(VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, data))
    model.EditRebuild3()


def move(app: Any, model: Any, name: str, x: float, y: float, z: float) -> dict:
    comp = find_component(model, name)
    if comp.IsFixed():
        raise RuntimeError(f"{name} ist fixiert: erst action='float'.")
    _set_origin(app, model, comp, x, y, z)
    return describe(comp)


def set_fixed(model: Any, name: str, fixed: bool) -> dict:
    comp = find_component(model, name)
    model.ClearSelection2(True)
    comp.Select4(False, None, False)
    asm = assembly_doc(model)
    asm.FixComponent() if fixed else asm.UnfixComponent()
    model.ClearSelection2(True)
    return describe(comp)


def delete(model: Any, name: str) -> str:
    comp = find_component(model, name)
    model.ClearSelection2(True)
    comp.Select4(False, None, False)
    if not ext(model).DeleteSelection2(1 | 2):
        raise RuntimeError(f"{name} konnte nicht gelöscht werden.")
    return f"{name} gelöscht"


# --- Auswahl für Verknüpfungen ----------------------------------------------------------------------------------------

def _component_plane(comp: Any, plane: str) -> Any:
    idx = PLANES.get(plane.strip().lower())
    if idx is None:
        raise ValueError("plane muss front, top oder right sein.")
    planes, feat = [], comp.FirstFeature()
    while feat is not None and len(planes) < 3:
        f = cast(feat, "IFeature")
        if f.GetTypeName2() == "RefPlane":
            planes.append(f)
        feat = f.GetNextFeature()
    if len(planes) < 3:
        raise RuntimeError(f"Standardebenen von {comp.Name2} nicht gefunden.")
    return planes[idx]


def _to_component(comp: Any, p: Sequence[float]) -> tuple[float, float, float]:
    """Baugruppenpunkt (m) in Komponentenkoordinaten (m). SolidWorks: w = l·R + t (Zeilenvektor, R orthonormal),
    also l = (w - t)·Rᵀ."""
    d = cast(comp.Transform2, "IMathTransform").ArrayData
    r = [d[0:3], d[3:6], d[6:9]]
    v = [p[j] - d[9 + j] for j in range(3)]
    return tuple(sum(v[j] * r[i][j] for j in range(3)) for i in range(3))


def _pick_in_component(app: Any, comp: Any, kind: str, p_mm: Sequence[float]) -> Any:
    local = _to_component(comp, [mm(v) for v in p_mm])
    best, best_d = None, float("inf")
    bodies = comp.GetBodies3(0)
    bodies = bodies[0] if isinstance(bodies, tuple) and bodies and isinstance(bodies[0], (tuple, list)) else bodies
    for body in bodies or ():
        b = cast(body, "IBody2")
        items = b.GetEdges() if kind == "edge" else b.GetFaces()
        for ent in items or ():
            e = cast(ent, "IEdge" if kind == "edge" else "IFace2")
            q = e.GetClosestPointOn(*local)  # Körpergeometrie liegt in Teilekoordinaten
            if not q:
                continue
            d = sum((q[i] - local[i]) ** 2 for i in range(3)) ** 0.5
            if d < best_d:
                best, best_d = e, d
    what = "Kante" if kind == "edge" else "Fläche"
    if best is None or best_d * 1000 > PICK_TOLERANCE_MM:
        near = f" (nächste {best_d * 1000:.2f} mm entfernt)" if best is not None else ""
        raise ValueError(f"Keine {what} von {comp.Name2} bei {list(p_mm)} mm{near}.")
    return best


def select_ref(app: Any, model: Any, ref: dict, mark: int = 1) -> None:
    """ref: {"component": "Teil1-1", "plane": "front"} | {"component": ..., "face_point": [x,y,z]} |
    {"component": ..., "edge_point": [x,y,z]} | {"plane": "top"} (Ebene der Baugruppe)."""
    comp_name = ref.get("component")
    keys = [k for k in ("plane", "face_point", "edge_point") if ref.get(k) is not None]
    if len(keys) != 1:
        raise ValueError("Jede Referenz braucht genau eines von plane, face_point oder edge_point.")
    key = keys[0]
    sd = cast(model.SelectionManager, "ISelectionMgr").CreateSelectData()
    sd.Mark = mark
    if comp_name is None:
        if key != "plane":
            raise ValueError("Ohne component geht nur plane (Ebene der Baugruppe).")
        ok = standard_plane(model, ref["plane"]).Select2(True, mark)
    else:
        comp = find_component(model, comp_name)
        if key == "plane":
            ok = _component_plane(comp, ref["plane"]).Select2(True, mark)
        else:
            ent = _pick_in_component(app, comp, "face" if key == "face_point" else "edge", ref[key])
            ok = cast(ent, "IEntity").Select4(True, sd)
    if not ok:
        raise RuntimeError(f"Referenz {ref} konnte nicht ausgewählt werden.")


def mate(app: Any, model: Any, kind: str, a: dict, b: dict, distance: float = 0.0, angle_deg: float = 0.0,
         align: str = "closest", flip: bool = False) -> str:
    asm = assembly_doc(model)
    if kind not in MATE_TYPES:
        raise ValueError(f"kind muss eines von {', '.join(MATE_TYPES)} sein.")
    if align not in ALIGN:
        raise ValueError(f"align muss eines von {', '.join(ALIGN)} sein.")
    model.ClearSelection2(True)
    select_ref(app, model, a)
    select_ref(app, model, b)
    result = asm.AddMate5(MATE_TYPES[kind], ALIGN[align], flip, mm(distance), 0.0, 0.0, 1.0, 1.0, rad(angle_deg),
                          0.0, 0.0, False, False, 0)
    feat, err = (result if isinstance(result, tuple) else (result, 1))
    model.ClearSelection2(True)
    if feat is None:
        raise RuntimeError(f"Verknüpfung {kind} fehlgeschlagen: {MATE_ERRORS.get(err, 'unbekannter Fehler')}.")
    model.EditRebuild3()
    return f"{kind}-Verknüpfung erstellt ({_ref_label(a)} / {_ref_label(b)})"


def _ref_label(ref: dict) -> str:
    return ref.get("component") or "Baugruppe"
