"""Features auf bestehender Geometrie: löschen, Kanten (Verrundung/Fase), Spiegeln, Muster, Wandung, Material.
Verwandte Funktionen sind in je einem Tool mit `kind`/`action` gebündelt, damit die Tool-Liste kurz bleibt."""
from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from .. import features
from ..com_bridge import bridge
from ..helpers import active_model


def _choice(value: str, options: tuple[str, ...], field: str) -> str:
    v = value.strip().lower()
    if v not in options:
        raise ValueError(f"{field} muss eines von {', '.join(options)} sein.")
    return v


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def delete_feature(name: str, with_children: bool = True) -> str:
        """Löscht ein Feature (Name aus get_feature_tree) samt seiner Skizze. with_children=True löscht abhängige
        Features mit, sonst schlägt es fehl, wenn andere darauf aufbauen. Auch für lose Skizzen."""
        return bridge.run(lambda app: features.delete_feature(active_model(app), name, with_children))

    @mcp.tool()
    def edge_feature(kind: str, size_mm: float, feature: str | None = None,
                     edge_points: list[list[float]] | None = None, angle_deg: float = 45.0) -> str:
        """Kanten bearbeiten. kind='fillet': Verrundung mit Radius size_mm (tangentiale Kanten laufen mit).
        kind='chamfer': Fase mit Abstand size_mm und Winkel angle_deg.
        Kanten wählen: feature='Boss-Extrude1' nimmt alle Kanten dieses Features, edge_points=[[x,y,z], ...]
        (mm, genau auf der Kante, z. B. Mitte einer Blockkante aus get_bounding_box) einzelne Kanten; kombinierbar."""
        k = _choice(kind, ("fillet", "chamfer"), "kind")

        def job(app: Any) -> str:
            model = active_model(app)
            if k == "fillet":
                return features.fillet(model, size_mm, feature, edge_points)
            return features.chamfer(model, size_mm, angle_deg, feature, edge_points)

        return bridge.run(job)

    @mcp.tool()
    def mirror_feature(feature_names: list[str], plane: str = "right") -> str:
        """Spiegelt Features (Namen aus get_feature_tree) an einer Standardebene durch den Ursprung:
        front (XY, spiegelt z), top (XZ, spiegelt y), right (YZ, spiegelt x)."""
        return bridge.run(lambda app: features.mirror(active_model(app), feature_names, plane))

    @mcp.tool()
    def pattern(kind: str, feature_names: list[str], axis: str, count: int, spacing_mm: float = 0.0,
                total_angle_deg: float = 360.0, axis2: str | None = None, count2: int = 1,
                spacing2_mm: float = 0.0) -> str:
        """Muster von Features (Namen aus get_feature_tree); count zählt das Original mit.
        kind='linear': entlang der Modellachse axis (x/y/z) im Abstand spacing_mm (negativ = Gegenrichtung);
        optional zweite Richtung axis2/count2/spacing2_mm für ein Raster.
        kind='circular': um die Modellachse axis durch den Ursprung, gleichmäßig über total_angle_deg verteilt
        (Lochkreis, Speichen, Zähne)."""
        k = _choice(kind, ("linear", "circular"), "kind")

        def job(app: Any) -> str:
            model = active_model(app)
            if k == "linear":
                if not spacing_mm:
                    raise ValueError("spacing_mm angeben.")
                return features.linear_pattern(model, feature_names, axis, count, spacing_mm,
                                               axis2, count2, spacing2_mm)
            return features.circular_pattern(model, feature_names, axis, count, total_angle_deg)

        return bridge.run(job)

    @mcp.tool()
    def shell(thickness_mm: float, open_face_points: list[list[float]], outward: bool = False) -> str:
        """Wandung: höhlt den Körper mit Wandstärke thickness_mm aus. open_face_points=[[x,y,z], ...] (mm, genau auf
        der Fläche) sind die Flächen, die offen bleiben (z. B. Deckel eines Gehäuses). outward=True legt die Wand
        nach außen."""
        return bridge.run(lambda app: features.shell(active_model(app), thickness_mm, open_face_points, outward))

    @mcp.tool()
    def material(action: str = "list", name: str = "", database: str | None = None) -> Any:
        """Material. action='list': Materialien der installierten Datenbanken, gefiltert nach name
        (z. B. 'AISI', '6061', 'ABS'; englische Originalnamen). action='set': weist dem aktiven Teil das Material
        name zu (genauer Name aus der Liste); danach liefert get_mass_properties die echte Masse."""
        a = _choice(action, ("list", "set"), "action")
        if a == "list":
            return features.list_materials(name)[:200]
        if not name:
            raise ValueError("name angeben.")
        return bridge.run(lambda app: features.set_material(active_model(app), name, database))
