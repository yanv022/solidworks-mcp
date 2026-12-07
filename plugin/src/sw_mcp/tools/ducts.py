"""Kanal-Domäne: Wand-/Leitungsführungs-/Verdrahtungs-/Brüstungskanäle, Zubehör, Extrusionswerkzeug.

Alle Maße in mm. Die Werte sind Konzept-Richtwerte, keine Herstellerdaten.
"""
from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from .. import cad
from .. import duct_profiles as dp
from ..com_bridge import bridge, cast, find_template
from ..helpers import active_model, ext
from ..units import to_mm

DEFAULT_SIZE = {  # breite, hoehe
    "leitungsfuehrung": (40.0, 60.0),
    "verdrahtung": (60.0, 80.0),
    "bruestung": (100.0, 80.0),
}


def _new_part(app: Any) -> Any:
    model = cast(app.NewDocument(find_template(app, "part"), 0, 0.0, 0.0), "IModelDoc2")
    if model is None:
        raise RuntimeError("Neues Teil konnte nicht angelegt werden.")
    return model


def _resolve(typ: str, breite: float | None, hoehe: float | None, wand: float | None):
    key = typ.strip().lower()
    if key not in dp.PRESETS:
        raise ValueError(f"typ muss eines von {', '.join(dp.PRESETS)} sein.")
    preset = dp.PRESETS[key]
    dw, dh = DEFAULT_SIZE[key]
    return key, preset, breite or dw, hoehe or dh, wand or preset["wall"]


def _summary(model: Any) -> dict:
    box = cast(model, "IPartDoc").GetPartBox(True)
    mp = cast(ext(model).CreateMassProperty(), "IMassProperty")
    return {
        "teil": model.GetTitle(),
        "groesse_mm": [round(to_mm(box[i + 3] - box[i]), 2) for i in range(3)],
        "volumen_cm3": round(mp.Volume * 1e6, 3),
        "features": [],
    }


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def list_duct_presets() -> dict:
        """Verfügbare Kanaltypen mit Standardmaßen (Breite x Höhe, Wandstärke) - Konzeptwerte."""
        return {
            k: {"breite_mm": DEFAULT_SIZE[k][0], "hoehe_mm": DEFAULT_SIZE[k][1],
                "wandstaerke_mm": v["wall"], "deckel_mm": v["lid_t"], "mittelsteg": v["rib"],
                "seitenschlitze": v["slots"]}
            for k, v in dp.PRESETS.items()
        }

    @mcp.tool()
    def create_duct(typ: str = "leitungsfuehrung", breite_mm: float | None = None, hoehe_mm: float | None = None,
                    laenge_mm: float = 1000.0, wandstaerke_mm: float | None = None, mit_deckel: bool = True,
                    mittelsteg: bool | None = None, seitenschlitze: bool | None = None,
                    schlitzbreite_mm: float = 4.0, zahnbreite_mm: float = 5.0, neues_teil: bool = True) -> dict:
        """Erzeugt einen Kanal-Prototyp: Unterteil (U-Profil mit Rastnasen) und optional Deckel (Rasthaken) als zwei Körper in einem Teil.
        typ: leitungsfuehrung | verdrahtung | bruestung. Verdrahtungskanäle bekommen Schlitze in den Seitenwänden.
        Das Profil liegt in der Front-Ebene, der Kanal läuft symmetrisch in Z (±laenge/2)."""

        def job(app: Any) -> dict:
            key, preset, w, h, wall = _resolve(typ, breite_mm, hoehe_mm, wandstaerke_mm)
            rib = preset["rib"] if mittelsteg is None else mittelsteg
            slots = preset["slots"] if seitenschlitze is None else seitenschlitze
            if rib and slots:
                raise ValueError("Mittelsteg und Seitenschlitze lassen sich nicht kombinieren (Schlitze würden den Steg schneiden).")
            model = _new_part(app) if neues_teil else active_model(app)
            steps = []
            cad.sketch_polygons(model, "front", [dp.base_profile(w, h, wall, rib)])
            steps.append(cad.extrude(model, laenge_mm, midplane=True))
            if slots:
                rects = dp.slot_rects(laenge_mm, wall, h, schlitzbreite_mm, zahnbreite_mm)
                if rects:
                    polys = [[(z0, y0), (z1, y0), (z1, y1), (z0, y1)] for z0, y0, z1, y1 in rects]
                    cad.sketch_polygons(model, "right", polys)
                    steps.append(cad.cut_through_all(model))
            if mit_deckel:
                cad.sketch_polygons(model, "front", [dp.lid_profile(w, h, wall, preset["lid_t"])])
                steps.append(cad.extrude(model, laenge_mm, midplane=True, merge=False))
            info = _summary(model)
            info["features"] = steps
            info["typ"] = key
            return info

        return bridge.run(job)

    @mcp.tool()
    def create_end_cap(typ: str = "leitungsfuehrung", breite_mm: float | None = None, hoehe_mm: float | None = None,
                       wandstaerke_mm: float | None = None, kappenstaerke_mm: float = 2.0,
                       steckertiefe_mm: float = 10.0) -> dict:
        """Endstück: Platte in Kanalaußenmaß (inkl. Deckelstärke) mit Steckzapfen für das Kanalinnere. Neues Teil."""

        def job(app: Any) -> dict:
            key, preset, w, h, wall = _resolve(typ, breite_mm, hoehe_mm, wandstaerke_mm)
            fit = dp.SnapFit()
            xi = w / 2 - wall
            half = xi - fit.lip - fit.clearance
            model = _new_part(app)
            steps = []
            top = h + preset["lid_t"]
            cad.sketch_polygons(model, "front", [[(-w / 2, 0), (w / 2, 0), (w / 2, top), (-w / 2, top)]])
            steps.append(cad.extrude(model, kappenstaerke_mm))
            y0, y1 = wall + fit.clearance, h - fit.clearance
            cad.sketch_polygons(model, "front", [[(-half, y0), (half, y0), (half, y1), (-half, y1)]])
            steps.append(cad.extrude(model, steckertiefe_mm, flip=True))
            info = _summary(model)
            info.update(features=steps, typ=key)
            return info

        return bridge.run(job)

    @mcp.tool()
    def create_bend(typ: str = "leitungsfuehrung", breite_mm: float | None = None, hoehe_mm: float | None = None,
                    wandstaerke_mm: float | None = None, innenradius_mm: float = 30.0, winkel_grad: float = 90.0,
                    umkehren: bool = False) -> dict:
        """Flacher Bogen (Winkelstück) des Unterteils: Kanalprofil wird um eine senkrechte Achse neben dem Profil rotiert. Neues Teil."""

        def job(app: Any) -> dict:
            key, preset, w, h, wall = _resolve(typ, breite_mm, hoehe_mm, wandstaerke_mm)
            model = _new_part(app)
            cad.begin_sketch(model, "front")
            cad.polyline(model, dp.base_profile(w, h, wall, preset["rib"]), closed=True)
            ax = w / 2 + innenradius_mm
            cad.centerline(model, ax, -10.0, ax, h + 10.0)
            cad.end_sketch(model)
            feat = cad.revolve(model, winkel_grad, reverse=umkehren)
            info = _summary(model)
            info.update(features=[feat], typ=key)
            return info

        return bridge.run(job)

    @mcp.tool()
    def derive_extrusion_die(teil: str = "unterteil", typ: str = "leitungsfuehrung",
                             breite_mm: float | None = None, hoehe_mm: float | None = None,
                             wandstaerke_mm: float | None = None, aufmass_prozent: float = 2.5,
                             plattenbreite_mm: float | None = None, plattenhoehe_mm: float | None = None,
                             dicke_mm: float = 30.0, bohrungsradius_mm: float = 4.5,
                             bohrungsrand_mm: float = 12.0) -> dict:
        """Vereinfachte Düsenplatte (Konzeptmodell für ein Extrusionswerkzeug) aus der Kanalkontur: Plattenrechteck mit
        Profil-Durchbruch (um aufmass_prozent vergrößert, als Ausgleich für Schwund) und vier Befestigungsbohrungen.
        teil: unterteil | deckel. Nicht fertigungsreif (kein Dorn, keine Einlaufgeometrie). Neues Teil."""

        def job(app: Any) -> dict:
            key, preset, w, h, wall = _resolve(typ, breite_mm, hoehe_mm, wandstaerke_mm)
            if teil.lower() == "unterteil":
                contour = dp.base_profile(w, h, wall, preset["rib"])
            elif teil.lower() == "deckel":
                contour = dp.lid_profile(w, h, wall, preset["lid_t"])
            else:
                raise ValueError("teil muss unterteil oder deckel sein.")
            contour = dp.center_at_origin(dp.scale_about_center(contour, 1 + aufmass_prozent / 100.0))
            x0, y0, x1, y1 = dp.bounds(contour)
            pw = plattenbreite_mm or (x1 - x0) + 80.0
            ph = plattenhoehe_mm or (y1 - y0) + 80.0
            if pw < (x1 - x0) + 2 * bohrungsrand_mm + 10 or ph < (y1 - y0) + 2 * bohrungsrand_mm + 10:
                raise ValueError("Platte zu klein für Profil und Bohrungen.")
            model = _new_part(app)
            steps = []
            cad.sketch_polygons(model, "front", [[(-pw / 2, -ph / 2), (pw / 2, -ph / 2), (pw / 2, ph / 2), (-pw / 2, ph / 2)]])
            steps.append(cad.extrude(model, dicke_mm))
            cad.sketch_polygons(model, "front", [contour])
            steps.append(cad.cut_through_all(model))
            cad.begin_sketch(model, "front")
            for sx in (-1, 1):
                for sy in (-1, 1):
                    cad.circle(model, sx * (pw / 2 - bohrungsrand_mm), sy * (ph / 2 - bohrungsrand_mm), bohrungsradius_mm)
            cad.end_sketch(model)
            steps.append(cad.cut_through_all(model))
            info = _summary(model)
            info.update(features=steps, typ=key, kanalteil=teil.lower(), aufmass_prozent=aufmass_prozent)
            return info

        return bridge.run(job)
