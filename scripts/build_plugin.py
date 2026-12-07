"""Refreshes the DuctForge plugin folder (plugin/) from the server sources.

Call: uv run python scripts/build_plugin.py
Copies src/sw_mcp (without the web UI), the MCP-only pyproject.toml, LICENSE and .python-version into plugin/, then
locks the dependencies (plugin/uv.lock) so `uv run --locked` installs exactly the tested versions.
Hand-written files in plugin/ (.claude-plugin/plugin.json, .mcp.json, main.py, README.md) are left as they are.
Run it after every change to src/sw_mcp, then commit plugin/.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin"


def main() -> None:
    target = PLUGIN / "src" / "sw_mcp"
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(ROOT / "src" / "sw_mcp", target, ignore=shutil.ignore_patterns("web", "__pycache__", "*.pyc"))
    shutil.copy2(ROOT / "mcpb" / "pyproject.toml", PLUGIN / "pyproject.toml")
    shutil.copy2(ROOT / "mcpb" / ".python-version", PLUGIN / ".python-version")
    shutil.copy2(ROOT / "LICENSE", PLUGIN / "LICENSE")
    subprocess.run(["uv", "lock", "--directory", str(PLUGIN)], check=True)
    files = [p for p in PLUGIN.rglob("*") if p.is_file() and ".venv" not in p.parts]
    big = [p.relative_to(PLUGIN) for p in files if p.stat().st_size >= 256 * 1024]
    print(f"plugin/: {len(files)} files" + (f"; 256 KiB or larger (held for review): {big}" if big else ""))


if __name__ == "__main__":
    main()
