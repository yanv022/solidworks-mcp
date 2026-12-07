"""Reine 2D-Geometrie der Kanalprofile (mm). Ohne SolidWorks testbar.

Koordinaten: x quer zum Kanal (0 = Mitte), y von der Kanalsohle (0) nach oben.
Die Profile liegen auf der Front-Ebene und werden mittig (Mittelebene) ausgetragen.
"""
from __future__ import annotations

from dataclasses import dataclass

Point = tuple[float, float]

# Richtwerte; die Maße sind Konzeptwerte und keine Herstellerdaten.
PRESETS: dict[str, dict] = {
    "leitungsfuehrung": {"wall": 2.0, "lid_t": 2.0, "rib": False, "slots": False},
    "verdrahtung": {"wall": 1.5, "lid_t": 1.5, "rib": False, "slots": True},
    "bruestung": {"wall": 2.0, "lid_t": 2.5, "rib": True, "slots": False},
}


@dataclass(frozen=True)
class SnapFit:
    lip: float = 1.0        # Höhe der Rastnase am Unterteil (nach innen)
    lip_offset: float = 3.0  # Abstand Oberkante -> Nase
    clearance: float = 0.2   # Spiel zwischen Deckel und Unterteil
    flange_t: float = 1.5    # Wandstärke der Deckel-Schenkel
    barb_h: float = 2.0      # Höhe des Rasthakens
    depth: float = 9.0       # Eintauchtiefe der Schenkel


def signed_area(pts: list[Point]) -> float:
    return 0.5 * sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]))


def _ccw(pts: list[Point]) -> list[Point]:
    return pts if signed_area(pts) > 0 else pts[::-1]


def _check(width: float, height: float, wall: float, fit: SnapFit) -> None:
    if wall <= 0 or width <= 2 * wall + 2 * fit.lip + 4 or height <= wall + fit.lip_offset + 2 * fit.lip + 4:
        raise ValueError("Kanal zu klein für die gewählte Wandstärke/Rastnase.")


def base_profile(width: float, height: float, wall: float, rib: bool = False,
                 fit: SnapFit = SnapFit()) -> list[Point]:
    """Unterteil: U-Profil (oben offen) mit Rastnasen an den Innenwänden, optional Mittelsteg."""
    _check(width, height, wall, fit)
    w2, xi = width / 2, width / 2 - wall
    a, lip = fit.lip_offset, fit.lip
    pts: list[Point] = [(-w2, 0), (w2, 0), (w2, height), (xi, height),
                        (xi, height - a), (xi - lip, height - a - lip), (xi, height - a - 2 * lip),
                        (xi, wall)]
    if rib:
        rw, rh = wall, height * 0.6
        pts += [(rw / 2, wall), (rw / 2, rh), (-rw / 2, rh), (-rw / 2, wall)]
    pts += [(-xi, wall),
            (-xi, height - a - 2 * lip), (-xi + lip, height - a - lip), (-xi, height - a),
            (-xi, height), (-w2, height)]
    return _ccw(pts)


def lid_profile(width: float, height: float, wall: float, lid_t: float,
                fit: SnapFit = SnapFit()) -> list[Point]:
    """Deckel: Platte auf dem Unterteil (y = height) mit zwei Schenkeln samt Rasthaken."""
    _check(width, height, wall, fit)
    w2, xi = width / 2, width / 2 - wall
    xo = xi - fit.lip - fit.clearance                       # Außenfläche der Schenkel
    yb = height - fit.lip_offset - 2 * fit.lip - fit.clearance  # Oberkante des Hakens
    xb = xi - fit.clearance                                 # Hakenspitze
    right = [(xo, height), (xo, yb), (xb, yb), (xo, yb - fit.barb_h), (xo, height - fit.depth),
             (xo - fit.flange_t, height - fit.depth), (xo - fit.flange_t, height)]
    if yb - fit.barb_h < height - fit.depth:
        raise ValueError("Eintauchtiefe des Deckels zu klein für den Rasthaken.")
    left = [(-x, y) for x, y in reversed(right)]
    pts = [(-w2, height + lid_t), (w2, height + lid_t), (w2, height)] + right + left + [(-w2, height)]
    return _ccw(pts)


def bounds(pts: list[Point]) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def scale_about_center(pts: list[Point], factor: float) -> list[Point]:
    x0, y0, x1, y1 = bounds(pts)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return [(cx + (x - cx) * factor, cy + (y - cy) * factor) for x, y in pts]


def center_at_origin(pts: list[Point]) -> list[Point]:
    x0, y0, x1, y1 = bounds(pts)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return [(x - cx, y - cy) for x, y in pts]


def slot_rects(length: float, wall: float, height: float, slot_w: float, tooth_w: float,
               margin: float = 10.0, bottom_margin: float | None = None) -> list[tuple[float, float, float, float]]:
    """Schlitze der Seitenwände als Rechtecke (z0, y0, z1, y1), symmetrisch um die Kanalmitte.

    z läuft von -length/2 bis +length/2 (Kanal ist mittig zur Front-Ebene ausgetragen).
    """
    y0 = wall + (bottom_margin if bottom_margin is not None else 4.0)
    usable = length - 2 * margin
    pitch = slot_w + tooth_w
    if usable < slot_w or y0 >= height:
        return []
    n = int((usable + tooth_w) // pitch)
    total = n * slot_w + (n - 1) * tooth_w
    start = -total / 2
    return [(start + i * pitch, y0, start + i * pitch + slot_w, height + 1.0) for i in range(n)]
