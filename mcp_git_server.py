#!/usr/bin/env python3
"""MCP server exposing a `clone_repository` tool over Streamable HTTP.

Built on the official MCP Python SDK (v2), so the wire protocol, lifecycle,
session handling and transport details are the SDK's responsibility.

Environment variables:
  PORT              HTTP port to listen on (default: 8080)
  HOST              Bind address (default: 0.0.0.0)
  TRANSPORT         "streamable-http" (default) or "stdio"
  MCP_PATH          HTTP path of the MCP endpoint (default: /mcp)
  STATELESS_HTTP    "true" to disable MCP sessions (default: false)
  JSON_RESPONSE     "true" to answer with plain JSON instead of SSE
  ALLOWED_HOSTS     Comma-separated Host allow-list; enables DNS-rebinding
                    protection when set (required when exposed publicly)
  ALLOWED_ORIGINS   Comma-separated Origin allow-list (optional)

  GIT_BINARY        Git executable (default: git)
  PAT               Personal access token used for authenticated clones
  GIT_HOST          Git host to clone from (default: github.com)
  CLONE_ROOT        Directory repositories are cloned into (default: ./repos)
  CLONE_TIMEOUT     Clone timeout in seconds (default: 600)
  CLONE_DEPTH       Clone depth, "full"/"0" for a complete clone (default: 1)
"""

from __future__ import annotations

import os
import sys

import anyio
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse

import git_clone

NAME = "mcp-git-server"
VERSION = "1.0.0"

PORT = int(os.environ.get("PORT", "8080"))
HOST = os.environ.get("HOST", "0.0.0.0")
MCP_PATH = os.environ.get("MCP_PATH", "/mcp")
STATELESS_HTTP = os.environ.get("STATELESS_HTTP", "false").lower() in ("1", "true", "yes")
JSON_RESPONSE = os.environ.get("JSON_RESPONSE", "false").lower() in ("1", "true", "yes")

INSTRUCTIONS = (
    "This server clones public or private git repositories. "
    "Call the `clone_repository` tool with an 'owner/name' identifier "
    "(for example 'octocat/Hello-World') whenever the user asks to clone, "
    "fetch, check out or download a repository. Credentials are configured "
    "on the server; never ask the user for a token."
)

mcp = MCPServer(NAME, version=VERSION, instructions=INSTRUCTIONS)


@mcp.tool()
async def clone_repository(repo_name: str) -> str:
    """Clone a git repository into the server's workspace.

    Args:
        repo_name: Repository identifier in 'owner/name' form, e.g.
            'modelcontextprotocol/python-sdk'. Do not pass URLs.
    """
    # Cloning is blocking; keep the event loop free for other MCP traffic.
    return await anyio.to_thread.run_sync(git_clone.clone_repository, repo_name)


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def transport_security() -> TransportSecuritySettings | None:
    """Optional DNS-rebinding protection for publicly reachable deployments."""
    allowed_hosts = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()]
    if not allowed_hosts:
        return None
    allowed_origins = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )


def main() -> None:
    transport = os.environ.get("TRANSPORT", "streamable-http").lower()

    print(f"{NAME} {VERSION}", file=sys.stderr)
    print(f"transport: {transport}", file=sys.stderr)

    if transport == "stdio":
        mcp.run(transport="stdio")
        return

    if transport != "streamable-http":
        raise SystemExit(f"unsupported TRANSPORT: {transport!r} (use 'streamable-http' or 'stdio')")

    print(f"listening on {HOST}:{PORT}{MCP_PATH}", file=sys.stderr)
    print(f"git: {os.environ.get('GIT_BINARY', 'git')} | host: {os.environ.get('GIT_HOST', 'github.com')}", file=sys.stderr)
    print(f"clone root: {os.environ.get('CLONE_ROOT', 'repos')}", file=sys.stderr)
    print(f"authentication: {'PAT' if os.environ.get('PAT') else 'none'}", file=sys.stderr)

    kwargs = {
        "host": HOST,
        "port": PORT,
        "streamable_http_path": MCP_PATH,
        "stateless_http": STATELESS_HTTP,
        "json_response": JSON_RESPONSE,
    }
    security = transport_security()
    if security is not None:
        kwargs["transport_security"] = security

    mcp.run(transport="streamable-http", **kwargs)


if __name__ == "__main__":
    main()
