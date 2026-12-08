"""SW_MCP_OUT_DIR: Platzhalter aus dem Erweiterungs-Manifest werden selbst aufgelöst."""
import os

os.environ.setdefault("SW_MCP_NO_PRELOAD", "1")

from sw_mcp.helpers import _documents_dir, _expand_out_dir  # noqa: E402


def test_documents_placeholder_is_expanded():
    result = _expand_out_dir("${DOCUMENTS}/SolidWorks MCP")
    assert "${" not in result
    assert os.path.normpath(result) == os.path.normpath(os.path.join(_documents_dir(), "SolidWorks MCP"))


def test_unset_user_config_falls_back_to_documents():
    result = _expand_out_dir("${user_config.output_dir}")
    assert result == os.path.join(_documents_dir(), "SolidWorks MCP")


def test_plain_path_and_empty_value():
    assert _expand_out_dir(r"C:\Temp\out") == r"C:\Temp\out"
    assert _expand_out_dir("") is None
    assert _expand_out_dir(None) is None
