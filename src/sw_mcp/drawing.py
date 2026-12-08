"""Zeichnungsableitung (läuft im COM-Thread): Blatt anlegen, Standardansichten + Isometrie, Maßstab, Modellbemaßungen."""
from __future__ import annotations

import os
from typing import Any

from .com_bridge import cast, find_template
from .helpers import resolve_out_path, save_as

DOC_PART, DOC_ASSEMBLY, DOC_DRAWING = 1, 2, 3
# Blattgröße -> (swDwgPaperSizes_e, Breite m, Höhe m), Querformat
SHEETS = {"A4": (6, 0.297, 0.210), "A3": (8, 0.420, 0.297), "A2": (9, 0.594, 0.420), "A1": (10, 0.841, 0.594),
          "A0": (11, 1.189, 0.841)}
# swInsertDimensionsMarkedForDrawing | swInsertholeCallout (nur 'Dimensions' = 8 liefert nichts)
INSERT_DIMENSIONS, INSERT_HOLE_CALLOUTS = 32768, 1048576
UNIT_SYSTEM, UNIT_MMGS, UNIT_DECIMALS = 263, 5, 49  # swUnitSystem, swUnitSystem_MMGS, swUnitsLinearDecimalPlaces
DISPLAY = {"hidden": 2, "visible": 1, "wireframe": 0, "shaded": 7}


FORMAT_DIRS = [r"C:\ProgramData\SOLIDWORKS"]
TEMPLATE_CUSTOM = 12  # swDwgTemplateCustom: Blattformat aus Datei (mit Schriftfeld)


def sheet_format(key: str) -> str:
    """Blattformat mit Schriftfeld, z. B. 'a3 - iso.slddrt' aus der englischen Installation; leer, wenn keines da."""
    import glob
    for base in FORMAT_DIRS:
        for std in ("iso", "din"):
            hits = sorted(glob.glob(os.path.join(base, "**", "sheetformat", f"{key.lower()} - {std}.slddrt"),
                                    recursive=True))
            hits.sort(key=lambda h: "english" not in h.lower())
            if hits:
                return hits[0]
    return ""


def _sheet_scale(sheet: Any) -> str:
    """Tatsächlicher Blattmaßstab, z. B. '1:2'."""
    props = sheet.GetProperties2()
    a, b = props[2], props[3]
    fmt = lambda v: str(int(v)) if float(v).is_integer() else f"{v:g}"  # noqa: E731
    return f"{fmt(a)}:{fmt(b)}"


def iso_view_name(source: Any) -> str:
    """Name der isometrischen Modellansicht in der Sprache der Installation (*Isometric, *Isometrisch, ...)."""
    names = source.GetModelViewNames() or ()
    return next((n for n in names if "iso" in n.lower()), "*Isometric")


def drawing_path(model_path: str, path: str | None) -> str:
    """Zielpfad der Zeichnung: angegeben (relativ = Ausgabeordner) oder neben dem Modell; nie überschreiben."""
    if path:
        full = resolve_out_path(path if path.lower().endswith(".slddrw") else path + ".slddrw")
        if os.path.exists(full):
            raise ValueError(f"{full} gibt es schon. Anderen Namen wählen.")
        return full
    base = os.path.splitext(model_path)[0]
    full, n = base + ".slddrw", 2
    while os.path.exists(full):
        full, n = f"{base}_{n}.slddrw", n + 1
    return full


def create(app: Any, source: Any, sheet: str, scale: tuple[int, int] | None, first_angle: bool, isometric: bool,
           dimensions: bool, display: str, path: str | None = None) -> dict:
    model_path = source.GetPathName()
    if source.GetType() not in (DOC_PART, DOC_ASSEMBLY):
        raise RuntimeError("Das aktive Dokument muss ein Teil oder eine Baugruppe sein.")
    if not model_path or not os.path.isfile(model_path):
        raise RuntimeError("Teil/Baugruppe erst speichern (save_document), dann create_drawing.")
    key = sheet.strip().upper()
    if key not in SHEETS:
        raise ValueError(f"sheet muss eines von {', '.join(SHEETS)} sein.")
    if display not in DISPLAY:
        raise ValueError(f"display muss eines von {', '.join(DISPLAY)} sein.")
    target = drawing_path(model_path, path)
    paper, w, h = SHEETS[key]

    doc = cast(app.NewDocument(find_template(app, "drawing"), paper, w, h), "IModelDoc2")
    if doc is None:
        raise RuntimeError("Zeichnung konnte nicht angelegt werden (Zeichnungsvorlage?).")
    drw = cast(doc, "IDrawingDoc")
    # Die mitgelieferte ISO-Vorlage steht teils auf Zoll: Zeichnung immer in mm (MMGS), 1 Nachkommastelle.
    doc_ext = cast(doc.Extension, "IModelDocExtension")
    doc_ext.SetUserPreferenceInteger(UNIT_SYSTEM, 0, UNIT_MMGS)
    doc_ext.SetUserPreferenceInteger(UNIT_DECIMALS, 0, 1)
    sh = cast(drw.GetCurrentSheet(), "ISheet")
    fmt = sheet_format(key)
    drw.SetupSheet5(sh.GetName(), paper, TEMPLATE_CUSTOM if fmt else 13, 1.0, 1.0, first_angle, fmt, w, h,
                    "Default", False)
    ok = drw.Create1stAngleViews2(model_path) if first_angle else drw.Create3rdAngleViews2(model_path)
    if not ok:
        raise RuntimeError("Standardansichten konnten nicht erzeugt werden.")
    # Ohne Vorgabe wählt SolidWorks beim Einfügen der Ansichten einen passenden Normmaßstab. Eine Vorgabe erst danach
    # setzen, sonst überschreibt die Vorlage sie.
    if scale:
        sh.SetScale(float(scale[0]), float(scale[1]), True, False)
    props = sh.GetProperties2()
    sheet_scale = props[2] / props[3]
    if isometric:
        iso = drw.CreateDrawViewFromModelView3(model_path, iso_view_name(source), w * 0.80, h * 0.70, 0.0)
        if iso is not None:  # Isometrie kleiner, damit sie neben den Ansichten Platz hat
            iso = cast(iso, "IView")
            iso.UseSheetScale = 0
            iso.ScaleDecimal = sheet_scale * 0.6
    views = []
    view = cast(drw.GetFirstView(), "IView")  # erstes "View" ist das Blatt selbst
    view = cast(view.GetNextView(), "IView") if view is not None else None
    while view is not None:
        view.SetDisplayMode4(False, DISPLAY[display], False, True, False)
        views.append(view)
        view = cast(view.GetNextView(), "IView")
    # Erst speichern: in einer ungespeicherten Zeichnung fügt InsertModelAnnotations keine Maße ein.
    save_as(doc, target)
    if dimensions:
        drw.InsertModelAnnotations3(0, INSERT_DIMENSIONS | INSERT_HOLE_CALLOUTS, True, False, False, False)
    dims = sum(v.GetDimensionCount4() for v in views)
    doc.ClearSelection2(True)
    doc.ForceRebuild3(False)
    save_as(doc, target)
    doc.ViewZoomtofit2()
    return {
        "titel": doc.GetTitle(),
        "blatt": key,
        "massstab": _sheet_scale(sh),
        "projektion": "Erster Winkel (ISO/DIN)" if first_angle else "Dritter Winkel (ANSI)",
        "ansichten": [v.GetName2() for v in views],
        "bemassungen": dims,
        "blattformat": os.path.basename(sheet_format(key)) or "ohne Schriftfeld",
        "datei": target,
        "hinweis": "Gespeichert. Export mit export_file('pdf') oder export_file('dxf').",
    }
