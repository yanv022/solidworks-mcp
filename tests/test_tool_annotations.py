"""Every tool must carry a title and read-only/destructive hints (required for the Claude directory)."""
import asyncio
import os

os.environ.setdefault("SW_MCP_NO_PRELOAD", "1")

from sw_mcp.server import TOOL_META, build  # noqa: E402


def test_every_tool_is_annotated():
    tools = asyncio.run(build().list_tools())
    assert {t.name for t in tools} == set(TOOL_META)
    for t in tools:
        assert t.title and t.annotations and t.annotations.title == t.title
        assert t.annotations.readOnlyHint is not None and t.annotations.destructiveHint is not None
