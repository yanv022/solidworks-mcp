"""Builds the Claude Desktop extension dist/solidworks-mcp-<version>.mcpb.

Call: uv run python scripts/build_mcpb.py
Needs Node.js (for npx @anthropic-ai/mcpb). The bundle is small: it holds the server code and a pyproject.toml;
Claude Desktop installs Python and the dependencies with uv when the extension first starts.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "mcpb"
STAGE = ROOT / "build" / "mcpb"
DIST = ROOT / "dist"
REPO = "https://github.com/yanv022/solidworks-mcp"

os.environ["SW_MCP_NO_PRELOAD"] = "1"  # only the tool list is needed, not the heavy libraries
sys.path.insert(0, str(ROOT / "src"))
from sw_mcp.server import build  # noqa: E402


def tool_list() -> list[dict]:
    tools = asyncio.run(build().list_tools())
    return [{"name": t.name, "description": (t.description or "").strip().splitlines()[0]} for t in tools]


def make_icon(path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch, Polygon

    fig = plt.figure(figsize=(2.56, 2.56), dpi=200)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1), ax.set_ylim(0, 1), ax.axis("off")
    ax.add_patch(FancyBboxPatch((0.04, 0.04), 0.92, 0.92, boxstyle="round,pad=0,rounding_size=0.18",
                                fc="#1f3a5f", ec="none"))
    # stylised U-shaped duct profile with a cover
    duct = [(0.24, 0.70), (0.32, 0.70), (0.32, 0.34), (0.68, 0.34), (0.68, 0.70), (0.76, 0.70),
            (0.76, 0.26), (0.24, 0.26)]
    ax.add_patch(Polygon(duct, closed=True, fc="white", ec="none"))
    ax.add_patch(FancyBboxPatch((0.20, 0.74), 0.60, 0.06, boxstyle="round,pad=0,rounding_size=0.02",
                                fc="#f2a33a", ec="none"))
    fig.savefig(path, transparent=True)
    plt.close(fig)


def manifest(version: str) -> dict:
    return {
        "manifest_version": "0.4",
        "name": "solidworks-mcp",
        "display_name": "SolidWorks MCP",
        "version": version,
        "description": "Lets Claude drive SolidWorks 2026 on this PC: sketches, extrusions, measurements, "
                       "exports and cable-duct tools.",
        "long_description": (
            "Claude controls the SolidWorks 2026 installation on this Windows PC over COM: create parts, sketch, "
            "extrude and cut, read mass properties and bounding boxes, take screenshots and export to STEP, STL, "
            "IGES, Parasolid, PDF or DXF. Ready-made tools build wiring ducts, cable trunking, end caps, bends and "
            "a simplified extrusion die. Images, PDFs, STL, STEP and Blender files can serve as templates.\n\n"
            "Requires Windows and a licensed SolidWorks 2026. The first start installs Python and the "
            "dependencies (a few hundred MB) and can take several minutes.\n\n"
            "Not affiliated with or endorsed by Dassault Systèmes. SOLIDWORKS is a trademark of Dassault Systèmes."
        ),
        "author": {"name": "yanv022", "url": "https://github.com/yanv022"},
        "repository": {"type": "git", "url": REPO},
        "homepage": REPO,
        "documentation": f"{REPO}#readme",
        "support": f"{REPO}/issues",
        "icon": "icon.png",
        "license": "MIT",
        "keywords": ["solidworks", "cad", "3d", "mechanical", "step", "stl", "duct"],
        "server": {
            "type": "uv",
            "entry_point": "main.py",
            "mcp_config": {
                "command": "uv",
                "args": ["run", "--directory", "${__dirname}", "main.py"],
                "env": {"SW_MCP_OUT_DIR": "${user_config.output_dir}"},
            },
        },
        "user_config": {
            "output_dir": {
                "type": "directory",
                "title": "Output folder",
                "description": "Where exported files (STEP, STL, screenshots, ...) are saved.",
                "default": "${DOCUMENTS}/SolidWorks MCP",
                "required": False,
            }
        },
        "tools": tool_list(),
        "compatibility": {"platforms": ["win32"], "runtimes": {"python": ">=3.11,<3.12"}},
    }


def main() -> None:
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    shutil.rmtree(STAGE, ignore_errors=True)
    STAGE.mkdir(parents=True)
    for name in ("main.py", "pyproject.toml", ".python-version", ".mcpbignore"):
        shutil.copy2(TEMPLATE / name, STAGE / name)
    shutil.copytree(ROOT / "src" / "sw_mcp", STAGE / "src" / "sw_mcp",
                    ignore=shutil.ignore_patterns("web", "__pycache__", "*.pyc"))
    shutil.copy2(ROOT / "LICENSE", STAGE / "LICENSE")
    make_icon(STAGE / "icon.png")
    (STAGE / "manifest.json").write_text(json.dumps(manifest(version), indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8")
    # Lock file so every user gets the same, tested dependency versions
    subprocess.run(["uv", "lock", "--directory", str(STAGE)], check=True)

    DIST.mkdir(exist_ok=True)
    out = DIST / f"solidworks-mcp-{version}.mcpb"
    npx = shutil.which("npx") or "npx"
    subprocess.run([npx, "-y", "@anthropic-ai/mcpb", "validate", str(STAGE / "manifest.json")], check=True)
    subprocess.run([npx, "-y", "@anthropic-ai/mcpb", "pack", str(STAGE), str(out)], check=True)
    print(f"Built {out} ({out.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
