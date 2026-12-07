"""Entry point of the Claude Desktop extension: runs the SolidWorks MCP server over stdio."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from sw_mcp.server import main  # noqa: E402

if __name__ == "__main__":
    main()
