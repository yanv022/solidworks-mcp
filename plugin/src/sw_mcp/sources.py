"""Quellen-Analyse: Bild, PDF, STL, STEP und Blender-Dateien werden OHNE SolidWorks ausgelesen.

Die Dateien dienen als Vorlage für eine neue Konstruktion in SolidWorks. Dieses Modul liefert dem Modell dafür
Maße, Körper-Infos, Querschnitte (als Polygone in mm) und Bilder. Alle Längen in mm.
Schwere Bibliotheken (trimesh, OCP, matplotlib, fitz) werden erst bei Gebrauch importiert.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .helpers import UPLOAD_DIR, resolve_input_path

KINDS = {
    ".png": "image", ".jpg": "image", ".jpeg": "image",
    ".pdf": "pdf",
    ".stl": "mesh",
    ".step": "step", ".stp": "step",
    ".blend": "blend",
}
AXES = "xyz"
# (u, v)-Achsen der Skizzenebene, wenn entlang der Achse extrudiert wird (Skizze auf Front: u=X, v=Y; Austrag in Z)
PLANE_AXES = {0: (1, 2), 1: (0, 2), 2: (0, 1)}
BLENDER_GLOBS = [r"C:\Program Files\Blender Foundation\Blender *\blender.exe",
                 r"C:\Program Files (x86)\Blender Foundation\Blender *\blender.exe"]


def source_path(name: str) -> Path:
    return Path(resolve_input_path(name))


def kind_of(path: Path) -> str:
    kind = KINDS.get(path.suffix.lower())
    if kind is None:
        raise ValueError(f"Nicht unterstützter Dateityp {path.suffix}. Möglich: {', '.join(sorted(KINDS))}")
    return kind


# ---------------------------------------------------------------- Netz laden

def _find_blender() -> str:
    import glob

    env = os.environ.get("BLENDER_EXE")
    if env and os.path.isfile(env):
        return env
    hits: list[str] = []
    for pattern in BLENDER_GLOBS:
        hits += glob.glob(pattern)
    if not hits:
        raise RuntimeError("Blender nicht gefunden. Installiere Blender oder setze BLENDER_EXE, "
                           "oder exportiere die Szene aus Blender als STL/STEP und lade diese hoch.")
    return sorted(hits)[-1]


BLENDER_SCRIPT = r'''
import bpy, json, sys
out = sys.argv[sys.argv.index("--") + 1]
objs = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.visible_get()]
if not objs:
    print("SWINFO " + json.dumps({"error": "keine sichtbaren Mesh-Objekte"})); sys.exit(0)
bpy.ops.object.select_all(action="DESELECT")
for o in objs:
    o.select_set(True)
bpy.context.view_layer.objects.active = objs[0]
bpy.ops.wm.stl_export(filepath=out, export_selected_objects=True, apply_modifiers=True)
u = bpy.context.scene.unit_settings
print("SWINFO " + json.dumps({"system": u.system, "scale_length": u.scale_length, "length_unit": u.length_unit,
                              "objects": [o.name for o in objs]}))
'''


def _blend_to_stl(path: Path) -> tuple[Path, dict]:
    cache = Path(UPLOAD_DIR) / ".cache"
    cache.mkdir(parents=True, exist_ok=True)
    out = cache / (path.stem + ".stl")
    info_file = cache / (path.stem + ".json")
    if out.is_file() and info_file.is_file() and out.stat().st_mtime >= path.stat().st_mtime:
        return out, json.loads(info_file.read_text(encoding="utf-8"))
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as fh:
        fh.write(BLENDER_SCRIPT)
        script = fh.name
    try:
        # stdin=DEVNULL ist wichtig: sonst erbt Blender die stdin-Leitung des MCP-Servers (JSON-RPC) und hängt bzw. liest mit.
        proc = subprocess.run([_find_blender(), "--background", str(path), "--python", script, "--", str(out)],
                              capture_output=True, text=True, timeout=240, stdin=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        os.unlink(script)
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("SWINFO ")), None)
    if line is None or not out.is_file():
        raise RuntimeError(f"Blender konnte die Datei nicht umwandeln: {(proc.stderr or proc.stdout)[-400:]}")
    info = json.loads(line[len("SWINFO "):])
    if "error" in info:
        raise RuntimeError(f"Blender-Datei enthält {info['error']}.")
    info_file.write_text(json.dumps(info), encoding="utf-8")
    return out, info


def _as_face(shape):
    """TopoDS_Shape -> TopoDS_Face (OCP 8: Modulfunktion Face, ältere Versionen: statische Methode Face_s)."""
    from OCP.TopoDS import TopoDS

    return TopoDS.Face_s(shape) if hasattr(TopoDS, "Face_s") else TopoDS.Face(shape)


def _step_shape(path: Path):
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader

    reader = STEPControl_Reader()
    if reader.ReadFile(str(path)) != IFSelect_RetDone:
        raise RuntimeError("STEP-Datei konnte nicht gelesen werden.")
    reader.TransferRoots()
    return reader.OneShape()


def _step_mesh(shape):
    import numpy as np
    import trimesh
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location

    BRepMesh_IncrementalMesh(shape, 0.1, False, 0.3, True)
    verts: list[list[float]] = []
    faces: list[list[int]] = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = _as_face(exp.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is not None:
            trsf = loc.Transformation()
            base = len(verts)
            for i in range(1, tri.NbNodes() + 1):
                p = tri.Node(i).Transformed(trsf)
                verts.append([p.X(), p.Y(), p.Z()])
            for i in range(1, tri.NbTriangles() + 1):
                a, b, c = tri.Triangle(i).Get()
                if face.Orientation() == TopAbs_REVERSED:
                    a, b = b, a
                faces.append([base + a - 1, base + b - 1, base + c - 1])
        exp.Next()
    if not faces:
        raise RuntimeError("STEP-Datei enthält keine auswertbare Geometrie.")
    mesh = trimesh.Trimesh(np.array(verts), np.array(faces), process=True)
    return mesh


def load_mesh(path: Path):
    """Lädt STL/STEP/Blender als trimesh.Trimesh in mm. Gibt (mesh, hinweise) zurück."""
    import trimesh

    kind = kind_of(path)
    notes: list[str] = []
    if kind == "mesh":
        mesh = trimesh.load(str(path), force="mesh")
        notes.append("STL hat keine Einheit; es wird mm angenommen.")
    elif kind == "step":
        mesh = _step_mesh(_step_shape(path))
    elif kind == "blend":
        stl, info = _blend_to_stl(path)
        mesh = trimesh.load(str(stl), force="mesh")
        factor = float(info.get("scale_length", 1.0)) * 1000.0  # 1 Blender-Einheit = scale_length Meter
        mesh.apply_scale(factor)
        notes.append(
            f"Blender-Szene (Einheitensystem {info.get('system')}, Skala {info.get('scale_length')}): 1 Blender-Einheit = "
            f"{factor:g} mm. Objekte: {', '.join(info.get('objects', [])[:8])}. Wirken die Maße unplausibel, beim Nutzer "
            "ein Referenzmaß erfragen.")
    else:
        raise ValueError(f"{path.name} ist keine 3D-Datei.")
    return mesh, notes


# ---------------------------------------------------------------- Querschnitte

def _simplify(points, tol: float):
    from shapely.geometry import LinearRing

    ring = LinearRing(points)
    simple = ring.simplify(tol, preserve_topology=True)
    coords = list(simple.coords)[:-1]
    return coords if len(coords) >= 3 else list(ring.coords)[:-1]


def section_contours(mesh, axis: int, position: float, tol: float = 0.05) -> list[dict]:
    """Querschnitt senkrecht zur Achse bei position (mm): Liste {aussen, loecher} mit Koordinaten (u, v), nicht zentriert."""
    import numpy as np
    from shapely.geometry import Polygon

    normal = np.zeros(3)
    normal[axis] = 1.0
    origin = np.zeros(3)
    origin[axis] = position
    sec = mesh.section(plane_origin=origin, plane_normal=normal)
    if sec is None:
        return []
    u, v = PLANE_AXES[axis]
    loops = [np.asarray(d)[:, [u, v]] for d in sec.discrete if len(d) >= 4]
    polys = [Polygon(lp).buffer(0) for lp in loops]
    pairs = [(p, lp) for p, lp in zip(polys, loops) if not p.is_empty and p.area > 1e-6]
    pairs.sort(key=lambda t: -t[0].area)
    result: list[dict] = []
    outers: list[tuple[Polygon, dict]] = []
    for poly, loop in pairs:
        depth = sum(1 for other, _ in pairs if other is not poly and other.area > poly.area and other.contains(poly.representative_point()))
        if depth % 2 == 0:
            entry = {"aussen": [[round(x, 3), round(y, 3)] for x, y in _simplify(loop, tol)], "loecher": []}
            outers.append((poly, entry))
            result.append(entry)
        else:
            for outer, entry in reversed(outers):
                if outer.contains(poly.representative_point()):
                    entry["loecher"].append([[round(x, 3), round(y, 3)] for x, y in _simplify(loop, tol)])
                    break
    return result


def contours_area(contours: list[dict]) -> float:
    from shapely.geometry import Polygon

    total = 0.0
    for c in contours:
        total += Polygon(c["aussen"]).area - sum(Polygon(h).area for h in c["loecher"])
    return total


def center_contours(contours: list[dict], cu: float, cv: float) -> list[dict]:
    def shift(pts):
        return [[round(x - cu, 3), round(y - cv, 3)] for x, y in pts]

    return [{"aussen": shift(c["aussen"]), "loecher": [shift(h) for h in c["loecher"]]} for c in contours]


def bodies_of(mesh) -> list:
    """Zusammenhängende Einzelkörper (ohne Splitter). Sich berührende Körper werden getrennt geschnitten."""
    parts = mesh.split(only_watertight=False)
    if len(parts) <= 1:
        return [mesh]
    total = sum(float(p.area) for p in parts)
    return [p for p in parts if float(p.area) >= 0.005 * total] or [mesh]


FRACTIONS = (0.1, 0.3, 0.5, 0.7, 0.9)


def detect_prismatic(mesh, only_axis: int | None = None) -> dict | None:
    """Strangprofil-Erkennung: Querschnitt jedes Körpers entlang derselben Achse konstant (Abweichung <= 2 %)."""
    bodies = bodies_of(mesh)
    best = None
    for axis in ([only_axis] if only_axis is not None else range(3)):
        infos: list[dict] = []
        for body in bodies:
            lo, hi = float(body.bounds[0][axis]), float(body.bounds[1][axis])
            length = hi - lo
            if length < 1.0:
                infos = []
                break
            areas = [contours_area(section_contours(body, axis, lo + f * length)) for f in FRACTIONS]
            if min(areas) <= 0 or (max(areas) - min(areas)) / max(areas) > 0.02:
                infos = []
                break
            infos.append({"body": body, "laenge_mm": round(length, 3), "mitte_mm": round((lo + hi) / 2, 3),
                          "querschnittsflaeche_mm2": round(areas[2], 3),
                          "abweichung": round((max(areas) - min(areas)) / max(areas), 4)})
        if infos:
            longest = max(i["laenge_mm"] for i in infos)
            if best is None or longest > best["laenge_mm"]:
                best = {"achse": AXES[axis], "achse_index": axis, "laenge_mm": longest, "koerper": infos}
    return best


# ---------------------------------------------------------------- Analyse

def _step_features(shape) -> dict:
    from collections import Counter

    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp
    from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    import math

    names = {GeomAbs_Plane: "eben", GeomAbs_Cylinder: "zylinder", GeomAbs_Cone: "kegel",
             GeomAbs_Sphere: "kugel", GeomAbs_Torus: "torus"}
    counts: Counter = Counter()
    cyl: dict[tuple, dict] = {}
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = _as_face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        kind = names.get(surf.GetType(), "frei/andere")
        counts[kind] += 1
        if kind == "zylinder":
            c = surf.Cylinder()
            ax = c.Axis()
            d, p = ax.Direction(), ax.Location()
            span = math.degrees(surf.LastUParameter() - surf.FirstUParameter())
            props = GProp_GProps()
            BRepGProp.SurfaceProperties_s(face, props)
            key = (round(c.Radius(), 3), round(d.X(), 3), round(d.Y(), 3), round(d.Z(), 3),
                   round(p.X(), 2), round(p.Y(), 2), round(p.Z(), 2))
            entry = cyl.setdefault(key, {"radius_mm": key[0], "achse": [key[1], key[2], key[3]], "ort_mm": [key[4], key[5], key[6]],
                                         "winkel_grad": 0.0, "flaeche_mm2": 0.0})
            entry["winkel_grad"] = round(entry["winkel_grad"] + span, 1)
            entry["flaeche_mm2"] = round(entry["flaeche_mm2"] + props.Mass(), 2)
        exp.Next()
    cylinders = sorted(cyl.values(), key=lambda e: -e["flaeche_mm2"])[:30]
    return {"flaechen": dict(counts), "zylinderflaechen": cylinders}


def _extras_for_mesh(mesh) -> dict:
    parts = mesh.split(only_watertight=False)
    info: dict[str, Any] = {
        "dreiecke": int(len(mesh.faces)),
        "koerper": len(parts),
        "geschlossen": bool(mesh.is_watertight),
    }
    if mesh.is_watertight:
        info["volumen_cm3"] = round(float(mesh.volume) / 1000.0, 3)
        info["schwerpunkt_mm"] = [round(float(c), 2) for c in mesh.center_mass]
    info["oberflaeche_cm2"] = round(float(mesh.area) / 100.0, 2)
    return info


def analyze(path: Path) -> dict:
    kind = kind_of(path)
    out: dict[str, Any] = {"datei": path.name, "typ": kind}
    if kind == "image":
        import pymupdf as fitz  # PyMuPDF

        pix = fitz.Pixmap(str(path))
        out["bild_pixel"] = [pix.width, pix.height]
        out["hinweis"] = "Bild ansehen mit source_images; Maße nur übernehmen, wenn sie im Bild lesbar sind."
        return out
    if kind == "pdf":
        import pymupdf as fitz

        doc = fitz.open(str(path))
        out["seiten"] = doc.page_count
        out["text_je_seite"] = [doc[i].get_text().strip()[:2500] for i in range(min(doc.page_count, 5))]
        out["bilder_auf_seite_1"] = len(doc[0].get_images()) if doc.page_count else 0
        out["hinweis"] = "Zeichnungen mit source_images(name, seite) ansehen; Text oben enthält ggf. Maße/Stückliste."
        return out

    mesh, notes = load_mesh(path)
    lo, hi = mesh.bounds
    ext = [round(float(h - l), 3) for l, h in zip(lo, hi)]
    out["groesse_mm"] = {"x": ext[0], "y": ext[1], "z": ext[2]}
    out["min_mm"] = [round(float(v), 3) for v in lo]
    out["max_mm"] = [round(float(v), 3) for v in hi]
    out.update(_extras_for_mesh(mesh))
    if kind == "step":
        out.update(_step_features(_step_shape(path)))
    prism = detect_prismatic(mesh)
    if prism:
        axis = prism["achse_index"]
        u, v = PLANE_AXES[axis]
        cu, cv = float((lo[u] + hi[u]) / 2), float((lo[v] + hi[v]) / 2)
        body_profiles = []
        for i, info in enumerate(prism["koerper"], 1):
            contours = section_contours(info["body"], axis, info["mitte_mm"])
            body_profiles.append({
                "nr": i, "laenge_mm": info["laenge_mm"], "mitte_entlang_achse_mm": info["mitte_mm"],
                "querschnittsflaeche_mm2": info["querschnittsflaeche_mm2"],
                "profil_zentriert_mm": center_contours(contours, cu, cv),
            })
        out["strangprofil"] = {
            "achse": prism["achse"], "laenge_mm": prism["laenge_mm"], "anzahl_koerper": len(body_profiles),
            "koerper": body_profiles, "profil_versatz_mm": [round(cu, 3), round(cv, 3)],
            "hinweis": (f"Alle Körper haben entlang {prism['achse'].upper()} einen konstanten Querschnitt: Profile skizzieren und "
                        "austragen (oder build_from_source nutzen). Koordinaten (u, v) in mm, zentriert."),
        }
    else:
        out["strangprofil"] = None
        out["hinweis"] = ("Kein Strangprofil. Mit source_profile Querschnitte an verschiedenen Positionen holen und mit "
                          "Skizzen, extrude_boss und extrude_cut nachbauen; Zylinderflächen (bei STEP) sind Bohrungen/Zapfen.")
    if notes:
        out["einheiten_hinweise"] = notes
    return out


def profile_at(path: Path, axis: str, position_percent: float) -> dict:
    mesh, _ = load_mesh(path)
    if axis not in AXES:
        raise ValueError("axis muss x, y oder z sein.")
    idx = AXES.index(axis)
    lo, hi = mesh.bounds
    pos = float(lo[idx]) + (float(hi[idx]) - float(lo[idx])) * max(0.0, min(100.0, position_percent)) / 100.0
    u, v = PLANE_AXES[idx]
    cu, cv = float((lo[u] + hi[u]) / 2), float((lo[v] + hi[v]) / 2)
    per_body = []
    for i, body in enumerate(bodies_of(mesh), 1):
        contours = section_contours(body, idx, pos)
        if contours:
            per_body.append({"nr": i, "flaeche_mm2": round(contours_area(contours), 3),
                             "konturen": center_contours(contours, cu, cv)})
    return {
        "achse": axis, "position_mm": round(pos, 3), "laenge_entlang_achse_mm": round(float(hi[idx] - lo[idx]), 3),
        "koordinaten": f"(u, v) = ({AXES[u]}, {AXES[v]}) relativ zur Mitte der Bounding Box",
        "versatz_mm": [round(cu, 3), round(cv, 3)],
        "koerper": per_body,
    }


# ---------------------------------------------------------------- Bilder

def _fitz_png(path: Path, page: int = 1, max_px: int = 1800) -> bytes:
    import pymupdf as fitz

    doc = fitz.open(str(path))
    if page < 1 or page > doc.page_count:
        raise ValueError(f"Seite {page} existiert nicht (1 bis {doc.page_count}).")
    pg = doc[page - 1]
    rect = pg.rect
    zoom = min(3.0, max_px / max(rect.width, rect.height))
    pix = pg.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    return pix.tobytes("png")


def mesh_views_png(mesh, title: str = "") -> bytes:
    """Vorschau für Bildmodelle: Isoansicht plus beschriftete 2D-Querschnitte in der Mitte entlang X, Y und Z (mm)."""
    import io

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as MPath
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    from shapely.geometry import Polygon
    from shapely.geometry.polygon import orient

    lo, hi = mesh.bounds
    ext = hi - lo
    fig = plt.figure(figsize=(11, 9), dpi=100)

    # --- Isoansicht (lange Achsen werden zur Übersicht begrenzt gestaucht)
    faces = mesh.faces
    if len(faces) > 40000:
        faces = faces[np.random.default_rng(0).choice(len(faces), 40000, replace=False)]
    tris = mesh.vertices[faces]
    normals = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    norm = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, norm, out=np.zeros_like(normals), where=norm > 0)
    light = np.array([0.4, -0.6, 0.7])
    light /= np.linalg.norm(light)
    shade = 0.35 + 0.65 * np.abs(normals @ light)
    colors = np.stack([shade * 0.62, shade * 0.68, shade * 0.78, np.ones_like(shade)], axis=1)
    ax = fig.add_subplot(2, 2, 1, projection="3d", proj_type="ortho")
    ax.add_collection3d(Poly3DCollection(tris, facecolors=colors, edgecolors="none", linewidths=0))
    ax.set_xlim(lo[0], hi[0]); ax.set_ylim(lo[1], hi[1]); ax.set_zlim(lo[2], hi[2])
    ax.set_box_aspect(np.clip(ext / max(float(ext.max()), 1e-6), 0.2, 1.0))
    ax.view_init(elev=22, azim=-58)
    ax.set_title("Isometrisch (lange Achse ggf. gestaucht)", fontsize=10)
    ax.set_xlabel("X", fontsize=9); ax.set_ylabel("Y", fontsize=9); ax.set_zlabel("Z", fontsize=9)
    ax.tick_params(labelsize=6)

    # --- 2D-Schnitte in der Mitte entlang x, y, z
    bodies = bodies_of(mesh)
    palette = ["#4c78a8", "#e45756", "#54a24b", "#f58518"]
    for k, axis in enumerate((2, 1, 0)):
        a2 = fig.add_subplot(2, 2, k + 2)
        u, v = PLANE_AXES[axis]
        pos = float((lo[axis] + hi[axis]) / 2)
        drawn = False
        for i, body in enumerate(bodies):
            for c in section_contours(body, axis, pos, tol=0.02):
                poly = orient(Polygon(c["aussen"], c["loecher"]), 1.0)
                verts, codes = [], []
                for ring in [poly.exterior, *poly.interiors]:
                    pts = list(ring.coords)
                    verts += pts
                    codes += [MPath.MOVETO] + [MPath.LINETO] * (len(pts) - 2) + [MPath.CLOSEPOLY]
                a2.add_patch(PathPatch(MPath(verts, codes), facecolor=palette[i % 4], alpha=0.55, edgecolor="black", linewidth=0.8))
                drawn = True
        a2.set_xlim(lo[u] - 0.05 * ext[u] - 1, hi[u] + 0.05 * ext[u] + 1)
        a2.set_ylim(lo[v] - 0.05 * ext[v] - 1, hi[v] + 0.05 * ext[v] + 1)
        a2.set_aspect("equal")
        a2.grid(True, linewidth=0.3)
        a2.set_xlabel(f"{AXES[u].upper()} in mm  (Breite {ext[u]:.1f})", fontsize=9)
        a2.set_ylabel(f"{AXES[v].upper()} in mm  (Höhe {ext[v]:.1f})", fontsize=9)
        a2.tick_params(labelsize=7)
        a2.set_title(f"Schnitt senkrecht {AXES[axis].upper()} bei {pos:.1f} mm (Länge {ext[axis]:.1f})", fontsize=10)
        if not drawn:
            a2.text(0.5, 0.5, "kein Schnitt", transform=a2.transAxes, ha="center")
    fig.suptitle(f"{title}   Maße X × Y × Z: {ext[0]:.1f} × {ext[1]:.1f} × {ext[2]:.1f} mm   Körper: {len(bodies)}", fontsize=11)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


def source_png(path: Path, page: int = 1) -> bytes:
    kind = kind_of(path)
    if kind in ("image", "pdf"):
        return _fitz_png(path, page)
    mesh, _ = load_mesh(path)
    return mesh_views_png(mesh, path.name)
