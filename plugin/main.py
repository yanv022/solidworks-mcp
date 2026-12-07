"""Entry point of the DuctForge plugin: runs the CAD MCP server over stdio.

Exports go to Documents\DuctForge unless SW_MCP_OUT_DIR is set.
"""
import ctypes
import os
import sys


def _documents_folder() -> str:
    """The user's real Documents folder (also when Windows redirects it, e.g. to OneDrive)."""
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:  # 5 = CSIDL_PERSONAL
        return buf.value
    return os.path.join(os.path.expanduser("~"), "Documents")


os.environ.setdefault("SW_MCP_OUT_DIR", os.path.join(_documents_folder(), "DuctForge"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from sw_mcp.server import main  # noqa: E402

if __name__ == "__main__":
    main()
