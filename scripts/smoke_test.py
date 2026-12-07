"""End-to-End-Test gegen ein echtes SolidWorks. Aufruf: uv run python scripts/smoke_test.py [schritt ...]"""
import asyncio
import json
import sys
import traceback

from sw_mcp.server import build

mcp = build()


def call(tool: str, **args):
    try:
        res = asyncio.run(mcp.call_tool(tool, args))
        content = res[0] if isinstance(res, tuple) else res
        text = " ".join(getattr(c, "text", f"<{c.type}>") for c in content); text = " ".join(text.split())
        print(f"OK   {tool}({args}) -> {text[:170]}")
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL {tool}({args}) -> {type(exc).__name__}: {str(exc)[:400]}")
        return False


STEPS = {
    "basis": lambda: [
        call("sw_status"), call("new_part"), call("sketch_begin", plane="front"),
        call("sketch_add_rectangle", x0=-20, y0=0, x1=20, y1=30), call("sketch_end"),
        call("extrude_boss", depth_mm=100, midplane=True), call("get_bounding_box"),
        call("get_mass_properties"), call("get_feature_tree"), call("list_dimensions"),
        call("screenshot"), call("export_file", format="step", name="smoke_box"),
    ],
    "kanal": lambda: [
        call("create_duct", typ="leitungsfuehrung", breite_mm=40, hoehe_mm=60, laenge_mm=1000),
        call("get_bounding_box"), call("get_mass_properties"), call("screenshot"),
        call("export_file", format="step", name="smoke_kanal_lf"),
    ],
    "verdrahtung": lambda: [
        call("create_duct", typ="verdrahtung", laenge_mm=500), call("get_mass_properties"),
        call("screenshot"), call("export_file", format="step", name="smoke_kanal_vk"),
    ],
    "zubehoer": lambda: [
        call("create_end_cap"), call("screenshot"), call("create_bend"), call("screenshot"),
    ],
    "werkzeug": lambda: [
        call("derive_extrusion_die", typ="leitungsfuehrung"), call("get_mass_properties"),
        call("screenshot", view="front"), call("export_file", format="step", name="smoke_duese"),
    ],
}

if __name__ == "__main__":
    wanted = sys.argv[1:] or list(STEPS)
    for step in wanted:
        print(f"\n=== {step} ===")
        try:
            STEPS[step]()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
