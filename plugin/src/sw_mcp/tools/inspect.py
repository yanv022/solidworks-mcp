"""Modell auslesen/ändern: Feature-Baum, Maße, Masse, Bounding Box."""
from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from ..com_bridge import bridge, cast
from ..helpers import active_model, ext, iter_features
from ..units import mm, to_mm


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def get_feature_tree() -> list[dict]:
        """Feature-Baum des aktiven Dokuments (Name und Typ)."""

        def job(app: Any) -> list[dict]:
            return [
                {"name": f.Name, "typ": f.GetTypeName2()}
                for f in iter_features(active_model(app))
            ]

        return bridge.run(job)

    @mcp.tool()
    def get_mass_properties() -> dict:
        """Volumen (cm³), Oberfläche (cm²), Masse (g) und Schwerpunkt (mm). Masse nutzt die Dichte des Teils."""

        def job(app: Any) -> dict:
            mp = cast(ext(active_model(app)).CreateMassProperty(), "IMassProperty")
            com = mp.CenterOfMass
            return {
                "volumen_cm3": round(mp.Volume * 1e6, 4),
                "oberflaeche_cm2": round(mp.SurfaceArea * 1e4, 4),
                "dichte_kg_m3": round(mp.Density, 2),
                "masse_g": round(mp.Mass * 1000, 3),
                "schwerpunkt_mm": [round(to_mm(c), 3) for c in com],
            }

        return bridge.run(job)

    @mcp.tool()
    def get_bounding_box() -> dict:
        """Achsparallele Bounding Box des Teils oder der Baugruppe in mm (min, max, Größe)."""

        def job(app: Any) -> dict:
            model = active_model(app)
            if model.GetType() == 2:  # Baugruppe
                box = cast(model, "IAssemblyDoc").GetBox(0)
            else:
                box = cast(model, "IPartDoc").GetPartBox(True)
            lo = [round(to_mm(v), 3) for v in box[:3]]
            hi = [round(to_mm(v), 3) for v in box[3:]]
            return {"min_mm": lo, "max_mm": hi, "groesse_mm": [round(h - l, 3) for l, h in zip(lo, hi)]}

        return bridge.run(job)

    @mcp.tool()
    def list_dimensions() -> list[dict]:
        """Alle Bemaßungen der Features (Name wie 'D1@Boss-Extrude1', Wert in mm bzw. Grad)."""

        def job(app: Any) -> list[dict]:
            out, seen = [], set()
            for feat in iter_features(active_model(app)):
                dd = cast(feat.GetFirstDisplayDimension(), "IDisplayDimension")
                while dd is not None:
                    dim = cast(dd.GetDimension2(0), "IDimension")
                    if dim.FullName not in seen:  # Skizzenmaße erscheinen bei Skizze und Feature
                        seen.add(dim.FullName)
                        out.append({"name": dim.FullName, "wert": round(dim.SystemValue * 1000, 4)})
                    dd = cast(feat.GetNextDisplayDimension(dd), "IDisplayDimension")
            return out

        return bridge.run(job)

    @mcp.tool()
    def set_dimension(name: str, value_mm: float) -> dict:
        """Setzt eine Bemaßung (Name aus list_dimensions, Wert in mm) und baut neu auf."""

        def job(app: Any) -> dict:
            model = active_model(app)
            dim = cast(model.Parameter(name), "IDimension")
            if dim is None:
                raise ValueError(f"Bemaßung {name} nicht gefunden.")
            dim.SystemValue = mm(value_mm)
            model.ForceRebuild3(False)
            return {"name": name, "neu_mm": round(dim.SystemValue * 1000, 4)}

        return bridge.run(job)
