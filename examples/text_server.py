"""Standalone MCP text example. Install mcp[cli]==1.30.0 in your interpreter."""
import argparse
from typing import Annotated

import site
from pathlib import Path
deps = Path(__file__).resolve().parents[1] / ".deps"
if deps.is_dir():
    import sys
    sys.path.insert(0,str(deps))
    site.addsitedir(str(deps))

from mcp.server.fastmcp import FastMCP
from pydantic import Field

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, help="Use loopback Streamable HTTP instead of stdio")
    args = parser.parse_args()
    server = FastMCP("Text counter", host="127.0.0.1", port=args.port or 8000)

    @server.tool()
    def count_words(text: Annotated[str, Field(description="Plain text, not a path")]) -> dict[str, int]:
        """Count whitespace-separated words and Unicode characters in supplied text."""
        return {"words": len(text.split()), "characters": len(text)}

    server.run(transport="streamable-http" if args.port else "stdio")

if __name__ == "__main__":
    main()
