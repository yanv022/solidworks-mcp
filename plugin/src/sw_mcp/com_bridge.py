"""COM-Brücke: alle SolidWorks-Aufrufe laufen in genau einem STA-Thread."""
from __future__ import annotations

import concurrent.futures
import glob
import os
import queue
import threading
from typing import Any, Callable

import pythoncom
import win32com.client
from win32com.client import VARIANT, gencache

SW_PROGID = "SldWorks.Application"
TYPELIB = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\sldworks.tlb"
TEMPLATE_DIRS = [r"C:\ProgramData\SolidWorks", r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\data\templates"]

# Null-Objekt für IDispatch-Parameter (Callout, ExportData, ...)
NULL = VARIANT(pythoncom.VT_DISPATCH, None)


def byref_long() -> VARIANT:
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)


class SolidWorksBridge:
    def __init__(self) -> None:
        self._queue: queue.Queue = queue.Queue()
        self._app: Any = None
        self.module: Any = None
        self._thread = threading.Thread(target=self._loop, name="solidworks-com", daemon=True)
        self._thread.start()

    # ---- Thread-Infrastruktur -------------------------------------------------
    def _loop(self) -> None:
        pythoncom.CoInitialize()
        while True:
            fn, fut = self._queue.get()
            if not fut.set_running_or_notify_cancel():
                continue
            try:
                fut.set_result(fn())
            except BaseException as exc:  # noqa: BLE001 - wird an den Aufrufer weitergereicht
                fut.set_exception(exc)

    def run(self, fn: Callable[[Any], Any], timeout: float = 900) -> Any:
        """Führt fn(app) im COM-Thread aus und gibt das Ergebnis zurück."""
        fut: concurrent.futures.Future = concurrent.futures.Future()
        self._queue.put((lambda: fn(self._get_app()), fut))
        try:
            return fut.result(timeout)
        except pythoncom.com_error as exc:
            raise RuntimeError(f"SolidWorks-COM-Fehler: {exc}") from exc

    def run_noapp(self, fn: Callable[[], Any], timeout: float = 60) -> Any:
        fut: concurrent.futures.Future = concurrent.futures.Future()
        self._queue.put((fn, fut))
        return fut.result(timeout)

    # ---- nur im COM-Thread aufrufen ------------------------------------------
    def _get_app(self) -> Any:
        if self._app is not None:
            try:
                self._app.RevisionNumber()
                return self._app
            except Exception:  # noqa: BLE001 - SolidWorks wurde beendet
                self._app = None
        raw = win32com.client.Dispatch(SW_PROGID)  # startet SolidWorks falls nötig / hängt sich an
        mod = self._typed_module()
        self.module = mod
        app = mod.ISldWorks(raw._oleobj_)
        app.Visible = True
        self._app = app
        return app

    @staticmethod
    def _typed_module() -> Any:
        """Python-Wrapper (makepy) aus der Typbibliothek erzeugen; typisierte Aufrufe behandeln ByRef/Null korrekt."""
        tlb = pythoncom.LoadTypeLib(TYPELIB)
        guid, lcid, _syskind, major, minor, _flags = tlb.GetLibAttr()
        return gencache.EnsureModule(str(guid), lcid, major, minor)


bridge = SolidWorksBridge()


def find_template(app: Any, kind: str = "part") -> str:
    """Standard-Vorlage aus den Benutzereinstellungen, sonst erste gefundene Vorlage."""
    pref = {"part": 8, "assembly": 9, "drawing": 10}[kind]
    ext = {"part": "prtdot", "assembly": "asmdot", "drawing": "drwdot"}[kind]
    path = app.GetUserPreferenceStringValue(pref)
    if path and os.path.isfile(path):
        return path
    for base in TEMPLATE_DIRS:
        hits = sorted(glob.glob(os.path.join(base, "**", f"*.{ext}"), recursive=True))
        # bevorzugt die Hauptvorlage (part.prtdot / assembly.asmdot, bei Zeichnungen ISO/DIN) außerhalb von MBD
        preferred = [f"{kind}.{ext}"] + (["iso.drwdot", "din.drwdot"] if kind == "drawing" else [])
        for name in preferred:
            main = [h for h in hits if os.path.basename(h).lower() == name and "MBD" not in h]
            if main:
                return main[0]
        if hits:
            return hits[0]
    raise RuntimeError(f"Keine {kind}-Vorlage gefunden (Einstellungen → Dateipositionen → Dokumentvorlagen prüfen).")


def cast(obj: Any, iface: str) -> Any:
    """Untypisierte COM-Objekte (CDispatch) in den typisierten makepy-Wrapper einhüllen (nur im COM-Thread)."""
    if obj is None:
        return None
    if type(obj).__name__ == iface and type(obj).__module__.startswith("win32com.gen_py"):
        return obj
    return getattr(bridge.module, iface)(obj._oleobj_)
