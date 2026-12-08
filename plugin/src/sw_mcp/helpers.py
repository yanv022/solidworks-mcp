"""Gemeinsame Helfer für Tools. Alles hier läuft im COM-Thread (über bridge.run)."""
from __future__ import annotations

import os
import re
from typing import Any

from .com_bridge import cast


def _documents_dir() -> str:
    """Echter Dokumente-Ordner unter Windows (auch wenn OneDrive ihn umgeleitet hat)."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD),
                            ("d4", ctypes.c_ubyte * 8)]

            # FOLDERID_Documents {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
            fid = GUID(0xFDD39AD0, 0x238F, 0x46AF, (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
            buf = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(buf)) == 0:
                path = buf.value
                ctypes.windll.ole32.CoTaskMemFree(buf)
                if path:
                    return path
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Documents")


_PLACEHOLDERS = {
    "DOCUMENTS": _documents_dir,
    "HOME": lambda: os.path.expanduser("~"),
    "DESKTOP": lambda: os.path.join(os.path.expanduser("~"), "Desktop"),
    "DOWNLOADS": lambda: os.path.join(os.path.expanduser("~"), "Downloads"),
}


def _expand_out_dir(raw: str | None) -> str | None:
    """Ersetzt ${DOCUMENTS}, ${HOME} ... selbst: Claude Desktop reicht den Manifest-Standardwert
    teils unaufgelöst durch. Bleibt danach ein ${...} übrig (z. B. ${user_config.output_dir}
    ohne Wert), läuft die Erweiterung ohne Einstellung: dann Dokumente/SolidWorks MCP."""
    if not raw or not raw.strip():
        return None
    value = re.sub(r"\$\{(\w+)\}",
                   lambda m: _PLACEHOLDERS[m.group(1).upper()]() if m.group(1).upper() in _PLACEHOLDERS
                   else m.group(0),
                   raw.strip())
    if "${" in value:
        return os.path.join(_documents_dir(), "SolidWorks MCP")
    return os.path.expandvars(os.path.expanduser(value))


# SW_MCP_OUT_DIR setzt den Ausgabeordner (z. B. die Claude-Desktop-Erweiterung); sonst ./out im Projekt.
OUT_DIR = os.path.abspath(_expand_out_dir(os.environ.get("SW_MCP_OUT_DIR"))
                          or os.path.join(os.path.dirname(__file__), "..", "..", "out"))

PLANES = {"front": 0, "top": 1, "right": 2, "vorne": 0, "oben": 1, "rechts": 2}


def active_model(app: Any) -> Any:
    model = cast(app.ActiveDoc, "IModelDoc2")
    if model is None:
        raise RuntimeError("Kein Dokument offen. Erst new_part oder open_document aufrufen.")
    return model


def sketch_mgr(model: Any) -> Any:
    return cast(model.SketchManager, "ISketchManager")


def feat_mgr(model: Any) -> Any:
    return cast(model.FeatureManager, "IFeatureManager")


def ext(model: Any) -> Any:
    return cast(model.Extension, "IModelDocExtension")


def iter_features(model: Any):
    feat = cast(model.FirstFeature(), "IFeature")
    while feat is not None:
        yield feat
        feat = cast(feat.GetNextFeature(), "IFeature")


def standard_plane(model: Any, name: str) -> Any:
    """Front/Top/Right = die ersten drei RefPlanes (Namen sind je nach Sprache verschieden)."""
    idx = PLANES.get(name.strip().lower())
    if idx is None:
        raise ValueError("plane muss front, top oder right sein (vorne/oben/rechts geht auch).")
    planes = [f for f in iter_features(model) if f.GetTypeName2() == "RefPlane"]
    if len(planes) < 3:
        raise RuntimeError("Standardebenen nicht gefunden.")
    return planes[idx]


def last_feature(model: Any) -> Any:
    """Zuletzt angelegtes Feature. Die Abwicklung eines Blechteils steht immer am Ende des Baums und wird übersprungen."""
    for i in range(3):
        feat = cast(model.FeatureByPositionReverse(i), "IFeature")
        if feat is None or feat.GetTypeName2() != "FlatPattern":
            return feat
    return None


UPLOAD_DIR = os.path.join(OUT_DIR, "uploads")


def resolve_input_path(path: str) -> str:
    """Absoluter Pfad bleibt; ein bloßer Dateiname wird in out/uploads, dann out/ gesucht."""
    if os.path.isabs(path):
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Datei nicht gefunden: {path}")
        return path
    for base in (UPLOAD_DIR, OUT_DIR):
        candidate = os.path.join(base, path)
        if os.path.isfile(candidate):
            return candidate
    raise FileNotFoundError(f"Datei nicht gefunden: {path} (gesucht in out/uploads und out/)")


def ensure_out_dir() -> str:
    os.makedirs(OUT_DIR, exist_ok=True)
    return OUT_DIR


def resolve_out_path(path: str) -> str:
    """Relative Pfade landen in ./out, Ordner werden angelegt."""
    if not os.path.isabs(path):
        path = os.path.join(ensure_out_dir(), path)
    # einheitliche Trenner: SolidWorks hält 'a/b.x' und 'a\b.x' sonst für zwei Dateien
    path = os.path.normpath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def save_as(model: Any, path: str) -> None:
    """Speichert/exportiert je nach Endung (sldprt, step, stl, png, pdf ...)."""
    ok = ext(model).SaveAs(path, 0, 1, None, 0, 0)
    if isinstance(ok, tuple):  # makepy liefert (retval, errors, warnings) zurück
        ok = ok[0]
    if not ok or not os.path.isfile(path):
        raise RuntimeError(f"Speichern/Export nach {path} fehlgeschlagen.")
