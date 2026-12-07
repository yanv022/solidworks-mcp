"""Sitzung/Dokumente: Status, Öffnen, Speichern, Schließen, Screenshot."""
from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import FastMCP, Image

from ..com_bridge import bridge, cast, find_template
from ..helpers import active_model, ensure_out_dir, resolve_input_path, resolve_out_path, save_as

DOC_TYPES = {1: "Teil", 2: "Baugruppe", 3: "Zeichnung"}


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def sw_status() -> dict:
        """Verbindet mit SolidWorks (startet es bei Bedarf) und liefert Version und aktives Dokument."""

        def job(app: Any) -> dict:
            doc = cast(app.ActiveDoc, "IModelDoc2")
            return {
                "version": app.RevisionNumber(),
                "aktives_dokument": doc.GetTitle() if doc else None,
                "dokumenttyp": DOC_TYPES.get(doc.GetType()) if doc else None,
            }

        return bridge.run(job)

    @mcp.tool()
    def list_documents() -> list[dict]:
        """Listet alle in SolidWorks geöffneten Dokumente."""

        def job(app: Any) -> list[dict]:
            docs = [cast(d, "IModelDoc2") for d in (app.GetDocuments() or ())]
            return [
                {"titel": d.GetTitle(), "pfad": d.GetPathName(), "typ": DOC_TYPES.get(d.GetType())}
                for d in docs
            ]

        return bridge.run(job)

    @mcp.tool()
    def new_part() -> dict:
        """Legt ein neues, leeres Teil an (Standard-Teilevorlage) und macht es aktiv."""

        def job(app: Any) -> dict:
            model = cast(app.NewDocument(find_template(app, "part"), 0, 0.0, 0.0), "IModelDoc2")
            if model is None:
                raise RuntimeError("NewDocument lieferte kein Dokument.")
            return {"titel": model.GetTitle()}

        return bridge.run(job)

    @mcp.tool()
    def open_document(path: str) -> dict:
        """Öffnet eine SolidWorks-Datei (.sldprt/.sldasm/.slddrw), absoluter Pfad oder Dateiname aus ./out.
        Hochgeladene Quellen (Bild, PDF, STL, STEP, Blender) werden hier NICHT geöffnet: dafür analyze_source nutzen."""

        def job(app: Any) -> dict:
            full = resolve_input_path(path)
            ext = os.path.splitext(full)[1].lower()
            typ = {".sldprt": 1, ".sldasm": 2, ".slddrw": 3}.get(ext)
            if typ is None:
                raise ValueError("Nur .sldprt, .sldasm und .slddrw. Für STEP/STL/PDF/Bild/Blender: analyze_source verwenden.")
            result = app.OpenDoc6(full, typ, 1, "", 0, 0)
            model = cast(result[0] if isinstance(result, tuple) else result, "IModelDoc2")
            if model is None:
                raise RuntimeError(f"Konnte {full} nicht öffnen.")
            return {"titel": model.GetTitle(), "datei": full}

        return bridge.run(job)

    @mcp.tool()
    def save_document(path: str) -> dict:
        """Speichert das aktive Dokument unter path (z. B. 'kanal.sldprt'; relative Pfade landen in ./out)."""

        def job(app: Any) -> dict:
            full = resolve_out_path(path)
            save_as(active_model(app), full)
            return {"gespeichert": full}

        return bridge.run(job)

    @mcp.tool()
    def close_document(title: str | None = None) -> str:
        """Schließt das aktive Dokument (oder das mit dem angegebenen Titel) ohne zu speichern."""

        def job(app: Any) -> str:
            name = title or active_model(app).GetTitle()
            app.CloseDoc(name)
            return f"{name} geschlossen"

        return bridge.run(job)

    @mcp.tool()
    def rebuild() -> str:
        """Baut das aktive Dokument neu auf."""

        def job(app: Any) -> str:
            active_model(app).ForceRebuild3(False)
            return "ok"

        return bridge.run(job)

    @mcp.tool()
    def screenshot(view: str = "isometric") -> Image:
        """Bild der aktuellen Modellansicht. view: front, back, left, right, top, bottom, isometric."""
        names = {"front": 1, "back": 2, "left": 3, "right": 4, "top": 5, "bottom": 6, "isometric": 7}

        def job(app: Any) -> str:
            model = active_model(app)
            if view not in names:
                raise ValueError(f"view muss eines von {', '.join(names)} sein.")
            model.ShowNamedView2("", names[view])
            model.ViewZoomtofit2()
            try:  # etwas Rand, damit das Teil im (oft schmalen) Grafikfenster nicht am Rand abgeschnitten wird
                model.ActiveView.ZoomByFactor(0.8)
            except Exception:
                pass
            path = os.path.join(ensure_out_dir(), "screenshot.png")
            if os.path.exists(path):
                os.remove(path)
            save_as(model, path)
            return path

        return Image(path=bridge.run(job))
