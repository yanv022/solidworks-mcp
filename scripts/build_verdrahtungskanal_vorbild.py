"""Verdrahtungskanal nach Produktfoto (Reichelt V6K, Lochkanal mit Kammschlitzen) Schritt für Schritt in SolidWorks bauen.

Aufruf:  uv run python scripts/build_verdrahtungskanal_vorbild.py [pause_s]
Baut mit denselben Tools wie der MCP-Server: Profil mit Versteifungsstegen und Haken -> Kammschlitze (mit Einschnürung)
-> Bodenlöcher -> Deckel (halb aufgelegt) -> Farbe. pause_s = Wartezeit zwischen den Schritten (zum Zuschauen).
"""
from __future__ import annotations

import asyncio
import sys
import time

from sw_mcp.server import build

W, H, WALL, FLOOR, L = 60.0, 40.0, 2.0, 2.2, 360.0
SHIFT = 110.0  # Verschiebung des Deckels nach hinten (mm); vorne ist der Kanal auf SHIFT mm Länge offen
PAUSE = float(sys.argv[1]) if len(sys.argv) > 1 else 1.5
HALF = W / 2
INNER = HALF - WALL


def profile() -> list[list[float]]:
    """U-Profil: Boden mit 4 Versteifungsstegen, Wände mit nach innen geneigtem Haken an der Oberkante."""
    pts = [[-HALF, 0], [HALF, 0], [HALF, H], [INNER - 2.0, H], [INNER - 2.8, H - 1.2], [INNER, H - 2.0], [INNER, FLOOR]]
    for c in (18, 6, -6, -18):  # Stege von rechts nach links
        pts += [[c + 1.5, FLOOR], [c + 1.5, FLOOR + 1.6], [c - 1.5, FLOOR + 1.6], [c - 1.5, FLOOR]]
    pts += [[-INNER, FLOOR], [-INNER, H - 2.0], [-(INNER - 2.8), H - 1.2], [-(INNER - 2.0), H], [-HALF, H]]
    return pts


def slot(sw: float = 3.2, y0: float = 8.0, y1: float = H + 1.0, ymid: float = 24.0, pinch: float = 0.55) -> list[list[float]]:
    """Schlitz mit Einschnürung in der Mitte (Fingerverdickung), links unten bei x=0."""
    return [[0, y0], [sw, y0], [sw, ymid - 3], [sw - pinch, ymid - 1.5], [sw - pinch, ymid + 1.5], [sw, ymid + 3],
            [sw, y1], [0, y1], [0, ymid + 3], [pinch, ymid + 1.5], [pinch, ymid - 1.5], [0, ymid - 3]]


def lid() -> list[list[float]]:
    """Deckel mit zwei Schenkeln außen über den Wänden."""
    return [[-31.7, 36.5], [-30.2, 36.5], [-30.2, 40.3], [30.2, 40.3], [30.2, 36.5], [31.7, 36.5], [31.7, 42.1], [-31.7, 42.1]]


async def main() -> None:
    mcp = build()

    async def call(name: str, **kw):
        r = await mcp.call_tool(name, kw)
        content = r[0] if isinstance(r, tuple) else r
        txt = getattr(content[0], "text", "<bild>") if content else ""
        print(f"{name:28s} -> {str(txt).splitlines()[0][:90] if txt else ''}", flush=True)
        time.sleep(PAUSE)

    pitch, n = 7.0, 50
    x_first = -((n - 1) * pitch + 3.2) / 2

    await call("new_part")
    await call("sketch_begin", plane="front")
    await call("sketch_add_polyline", points=profile())
    await call("sketch_end")
    await call("extrude_boss", depth_mm=L, midplane=True)
    await call("screenshot", view="isometric")

    # Kammschlitze in beiden Seitenwänden (Skizze auf right, Schnitt durch alles)
    await call("sketch_begin", plane="right")
    await call("sketch_add_polyline_array", points=[[x_first + px, py] for px, py in slot()], count_x=n, pitch_x=pitch)
    await call("sketch_end")
    await call("extrude_cut", through_all=True)
    await call("screenshot", view="isometric")

    # Bodenlöcher: Langlöcher in den Feldern ±12, Rundlöcher bei 0 und ±24 (Skizze auf top, nur Boden wird getroffen)
    await call("sketch_begin", plane="top")
    for xc in (-12.0, 12.0):
        await call("sketch_add_rectangle_array", x0=xc - 1.5, y0=-170, x1=xc + 1.5, y1=-160, count_y=12, pitch_y=30)
    for xc in (-24.0, 0.0, 24.0):
        await call("sketch_add_circle_array", cx=xc, cy=-150, radius=2.0, count_y=11, pitch_y=30)
    await call("sketch_end")
    await call("extrude_cut", through_all=True)
    await call("screenshot", view="isometric")

    # Deckel nur auf der hinteren Hälfte, als eigener Körper
    await call("sketch_begin", plane="front")
    await call("sketch_add_polyline", points=lid())
    await call("sketch_end")
    # Deckel hat dieselbe Länge wie das Unterteil (L), ist aber um SHIFT nach hinten (-Z) verschoben: vorne bleibt der
    # Kanal offen, hinten steht der Deckel über (wie im Produktfoto). Die Skizzenebene liegt bei z=0, das Unterteil
    # reicht von -L/2 bis +L/2, der Deckel also von -L/2-SHIFT bis +L/2-SHIFT. Zwei Austragungen, zu einem Körper verschmolzen.
    await call("extrude_boss", depth_mm=L / 2 + SHIFT, midplane=False, merge=False, flip=True)
    await call("sketch_begin", plane="front")
    await call("sketch_add_polyline", points=lid())
    await call("sketch_end")
    await call("extrude_boss", depth_mm=L / 2 - SHIFT, midplane=False, merge=True)

    await call("set_appearance", red=0.66, green=0.68, blue=0.66, show_edges=False, glossy=0.25)
    await call("get_bounding_box")
    await call("set_camera", view="isometric", pitch_deg=-12.0, perspective=True, margin=0.85)


asyncio.run(main())
