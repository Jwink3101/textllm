"""Deterministic local MCP fixture; never contacts external services."""

import os
import sys

from mcp.server import MCPServer

server = MCPServer("textllm-test")


@server.tool()
def echo(value: str) -> dict:
    """Echo a value as structured JSON."""
    return {"value": value}


@server.tool()
def failure() -> str:
    """Return a deterministic execution error."""
    raise ValueError("fixture failure")


@server.tool()
def environment() -> str:
    """Read the explicit fixture environment value."""
    return os.environ.get("TEXTLLM_MCP_FIXTURE", "missing")


if __name__ == "__main__":
    if "-vv" in sys.argv:
        print("Fixture server diagnostic on stderr", file=sys.stderr, flush=True)
    if "--fail-startup" in sys.argv:
        sys.exit(21)
    server.run(transport="stdio")
