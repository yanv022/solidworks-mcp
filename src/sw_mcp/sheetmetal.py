"""Blech (läuft im COM-Thread): Basislasche, Kantenlasche, Saum, Abwicklung, DXF der Abwicklung.
Maße in mm, Winkel in Grad."""
from __future__ import annotations

import os
from typing import Any, Sequence

import pythoncom
from win32com.client import VARIANT

from .com_bridge import cast
from .features import find_feature, pick
from .helpers import feat_mgr, iter_features, last_feature
from .units import mm, rad

Point3 = Sequence[float]

FM_BASE_FLANGE = 34  # swFmBaseFlange (CreateDefinition; InsertSheetMetalBaseFlange2 liefert in 2026 nichts mehr)
END_BLIND, END_MIDPLANE = 0, 6
# swInsertEdgeFlangeOptions_e
EDGE_DEFAULT_RADIUS, EDGE_FLIP, EDGE_DEFAULT_RELIEF = 1, 2, 128
FLANGE_OFFSET_BLIND = 1  # swFlangeOffsetBlind: Laschenlänge = OffsetDistance
POSITION_MATERIAL_INSIDE = 1
RELIEF_RECTANGULAR = 1
HEM_TYPES = {"closed": 1, "open": 0, "teardrop": 2, "rolled": 3}
HEM_INSIDE = 0
SUPPRESS, UNSUPPRESS, THIS_CONFIG = 0, 1, 2
EXPORT_SHEET_METAL = 1  # swExportToDWG_ExportSheetMetal
DXF_GEOMETRY, DXF_BEND_LINES = 1, 4


def is_sheet_metal(model: Any) -> bool:
    return any(f.GetTypeName2() == "SheetMetal" for f in iter_features(model))


def _require_sheet_metal(model: Any) -> None:
    if not is_sheet_metal(model):
        raise RuntimeError("Das Teil ist kein Blechteil. Erst sheet_metal(action='base') aus einer Skizze.")


def _flat_pattern(model: Any) -> Any:
    fp = next((f for f in iter_features(model) if f.GetTypeName2() == "FlatPattern"), None)
    if fp is None:
        raise RuntimeError("Keine Abwicklung im Teil gefunden.")
    return fp


def _ensure_folded(model: Any) -> None:
    """Laschen und Säume nur am gebogenen Teil anbringen."""
    fp = _flat_pattern(model)
    if not fp.IsSuppressed():
        fp.SetSuppression2(SUPPRESS, THIS_CONFIG, None)
        model.EditRebuild3()


def base_flange(model: Any, sketch: str | None, thickness: float, radius: float | None, depth: float,
                k_factor: float, reverse: bool, midplane: bool) -> str:
    """Basislasche aus einer Skizze: geschlossenes Profil = ebene Platte, offenes Profil (Linienzug) = gekantetes
    Profil, das um depth ausgetragen wird."""
    if is_sheet_metal(model):
        raise RuntimeError("Das Teil ist schon ein Blechteil; weitere Laschen mit action='edge_flange'.")
    sk = find_feature(model, sketch) if sketch else last_feature(model)
    if sk is None or sk.GetTypeName2() != "ProfileFeature":
        raise ValueError("Keine Skizze gefunden: erst zeichnen und sketch_end, oder sketch='Skizze1' angeben.")
    if thickness <= 0:
        raise ValueError("thickness_mm muss > 0 sein.")
    fm = feat_mgr(model)
    model.ClearSelection2(True)
    if not sk.Select2(False, 0):
        raise RuntimeError(f"Skizze {sk.Name} konnte nicht ausgewählt werden.")
    d = cast(fm.CreateDefinition(FM_BASE_FLANGE), "IBaseFlangeFeatureData")
    d.OverrideDefaultSheetMetalParameters = True
    d.OverrideThickness = True
    d.Thickness = mm(thickness)
    d.OverrideRadius = True
    d.BendRadius = mm(radius if radius is not None else thickness)
    d.OverrideKFactor = True
    d.KFactor = k_factor
    d.ReverseThickness = reverse
    if depth:
        d.D1EndConditionType = END_MIDPLANE if midplane else END_BLIND
        d.D1EndConditionDistance = mm(depth)
    feat = fm.CreateFeature(d)
    model.ClearSelection2(True)
    if feat is None:
        raise RuntimeError("Basislasche fehlgeschlagen (geschlossenes Profil, oder offener Linienzug mit depth_mm?).")
    return cast(feat, "IFeature").Name


def edge_flange(model: Any, points: Sequence[Point3], length: float, angle_deg: float, radius: float | None,
                flip: bool) -> list[str]:
    """Kantenlasche an jeder Kante, auf der ein Punkt liegt (je Kante ein Feature; mehrere Kanten in einem Feature
    lehnt SolidWorks über die API ab)."""
    _require_sheet_metal(model)
    if not points:
        raise ValueError("edge_points angeben: je ein Punkt genau auf einer Außenkante.")
    if length <= 0:
        raise ValueError("length_mm muss > 0 sein.")
    _ensure_folded(model)
    return [_one_edge_flange(model, p, length, angle_deg, radius, flip) for p in points]


def _one_edge_flange(model: Any, point: Point3, length: float, angle_deg: float, radius: float | None,
                     flip: bool) -> str:
    angle = rad(angle_deg)
    edge = pick(model, "EDGE", point)
    model.ClearSelection2(True)
    sk = model.InsertSketchForEdgeFlange(edge, angle, flip)
    if sk is None:
        raise RuntimeError(f"Keine Lasche an der Kante bei {list(point)} möglich (Außenkante der Blechfläche?).")
    opts = EDGE_DEFAULT_RELIEF | (EDGE_DEFAULT_RADIUS if radius is None else 0) | (EDGE_FLIP if flip else 0)
    feat = feat_mgr(model).InsertSheetMetalEdgeFlange2(
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [edge]),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [sk]),
        opts, angle, mm(radius or 0.0), POSITION_MATERIAL_INSIDE, 0.0, RELIEF_RECTANGULAR, 0.5, 0.0, 0.0, 0, None)
    model.ClearSelection2(True)
    if feat is None:
        raise RuntimeError(f"Kantenlasche an {list(point)} fehlgeschlagen (Kante schon gebogen oder Lasche "
                           "kollidiert?).")
    feat = cast(feat, "IFeature")
    # Die Länge legt die automatisch erzeugte Skizze fest; über die Feature-Definition genau setzen.
    data = cast(feat.GetDefinition(), "IEdgeFlangeFeatureData")
    data.AccessSelections(model, None)
    data.OffsetType = FLANGE_OFFSET_BLIND
    data.OffsetDistance = mm(length)
    if not feat.ModifyDefinition(data, model, None):
        data.ReleaseSelectionAccess()
        raise RuntimeError(f"{feat.Name} angelegt, aber die Länge {length} mm ließ sich nicht setzen.")
    return feat.Name


def hem(model: Any, points: Sequence[Point3], kind: str, length: float, gap: float, radius: float,
        reverse: bool) -> str:
    _require_sheet_metal(model)
    if kind not in HEM_TYPES:
        raise ValueError(f"hem_type muss eines von {', '.join(HEM_TYPES)} sein.")
    if not points:
        raise ValueError("edge_points angeben: je ein Punkt genau auf einer Außenkante.")
    _ensure_folded(model)
    model.ClearSelection2(True)
    for p in points:
        if not cast(pick(model, "EDGE", p), "IEntity").Select4(True, None):
            raise RuntimeError(f"Kante bei {list(p)} konnte nicht ausgewählt werden.")
    feat = feat_mgr(model).InsertSheetMetalHem2(HEM_TYPES[kind], HEM_INSIDE, reverse, mm(length), mm(gap), rad(180),
                                                mm(radius), 0.0, None, True, RELIEF_RECTANGULAR, 0, True, 0.5, 0.0,
                                                0.0)
    model.ClearSelection2(True)
    if feat is None:
        raise RuntimeError("Saum fehlgeschlagen (gerade Außenkante? Länge kleiner als die Fläche?).")
    return cast(feat, "IFeature").Name


def set_flat(model: Any, flat: bool) -> str:
    _require_sheet_metal(model)
    fp = _flat_pattern(model)
    fp.SetSuppression2(UNSUPPRESS if flat else SUPPRESS, THIS_CONFIG, None)
    model.EditRebuild3()
    return "abgewickelt" if flat else "gebogen"


def export_flat_dxf(model: Any, path: str, bend_lines: bool = True) -> dict:
    _require_sheet_metal(model)
    model_path = model.GetPathName()
    if not model_path:
        raise RuntimeError("Teil erst speichern (save_document mit .sldprt), dann DXF der Abwicklung.")
    if os.path.exists(path):
        raise ValueError(f"{path} gibt es schon. Anderen Namen wählen.")
    opts = DXF_GEOMETRY | (DXF_BEND_LINES if bend_lines else 0)
    ok = cast(model, "IPartDoc").ExportToDWG2(path, model_path, EXPORT_SHEET_METAL, True, None, False, False,
                                              opts, None)
    if not ok or not os.path.isfile(path):
        raise RuntimeError(f"DXF-Export nach {path} fehlgeschlagen.")
    return {"datei": path}
