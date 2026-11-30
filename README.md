# mcp-git-server

A small MCP (Model Context Protocol) server that clones git repositories on
request. It exposes one MCP tool, `clone_repository`, over Streamable HTTP
(stdio is also supported), and runs fully inside a container.

> [!NOTE]
> I had this made mainly for my other project, [NPUStack](https://github.com/SamHarbi/NPUStack), which builds secure podman containers for agent usage. The official, reference mcp git server (mcp-server-git) omits repo creation and cloning as a security measure driven by scoping (You would scope an agent to an already cloned repo, etc). That doesn't work for NPUStack that well, since the agent is fully isolated from the host- with the expectation that all work in the agent container is agent driven. This project then 'closes' that gap and is deployed alongside mcp-server-git.


```
MCP client ──tools/call clone_repository──> mcp-git-server ──git clone──> /data/repos/owner/name
```

## Layout

| File | Purpose |
| --- | --- |
| `mcp_git_server.py` | MCP server: tool registration, health route, transport selection |
| `git_clone.py` | Clone logic (validation, auth, timeout, cleanup) — no MCP dependency |
| `Dockerfile` | Minimal image (`python:3.12-slim` + git), non-root |
| `compose.yaml` | Compose snippet for running it with a persistent clone volume |
| `Skills.md` | Agent-facing instructions for handling clone requests |
| `requirements.txt` | `mcp>=2,<3` (official MCP Python SDK) |

## Protocol compliance

The earlier hand-rolled version was **not** MCP-compliant: it had no
`initialize` lifecycle or version negotiation, no session handling
(`Mcp-Session-Id`), no `Accept`/`Content-Type` validation, no SSE framing, no
JSON-RPC error codes (`-32700`/`-32600`/…), and it returned HTTP errors instead
of `CallToolResult` objects with `isError`.

This version is built on the official MCP Python SDK v2, which implements the
protocol, so the server inherits:

- `initialize` / `notifications/initialized`, protocol-version negotiation,
  capabilities and `serverInfo`
- `tools/list` (with pagination), `tools/call` with `content[]` and `isError`
- JSON-RPC 2.0 conformance, error codes, `ping`, cancellation and progress
- Streamable HTTP: single `/mcp` endpoint, POST/GET/DELETE semantics, session
  IDs, `MCP-Protocol-Version` header validation, SSE or JSON responses, body
  size limits, optional DNS-rebinding (Host/Origin) protection
- stdio transport for local hosts

What it deliberately does **not** implement (all optional in the spec):

- resources, prompts and completions — only the `tools` capability is declared
- OAuth authorization on `/mcp` (the spec makes this optional); put it behind
  an authenticating proxy if the endpoint is exposed
- server-initiated notifications beyond what the SDK sends
- multi-replica session sharing (`STATELESS_HTTP=true` avoids sticky sessions)

"Fully compliant" therefore means: it conforms to every MUST for the
capabilities it advertises. It is not a kitchen-sink implementation of every
optional feature.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `PORT` | `8080` | HTTP port |
| `HOST` | `0.0.0.0` | Bind address |
| `TRANSPORT` | `streamable-http` | `streamable-http` or `stdio` |
| `MCP_PATH` | `/mcp` | MCP endpoint path |
| `STATELESS_HTTP` | `false` | Disable MCP sessions |
| `JSON_RESPONSE` | `false` | Plain JSON instead of SSE responses |
| `ALLOWED_HOSTS` | *(unset)* | Enables DNS-rebinding protection with this Host allow-list |
| `ALLOWED_ORIGINS` | *(unset)* | Origin allow-list (needed for browser clients) |
| `GIT_BINARY` | `git` | Git executable |
| `PAT` | *(unset)* | Personal access token for authenticated clones |
| `GIT_HOST` | `github.com` | Git host to clone from |
| `CLONE_ROOT` | `repos` (image: `/data/repos`) | Clone destination |
| `CLONE_TIMEOUT` | `600` | Clone timeout in seconds |
| `CLONE_DEPTH` | `1` | Shallow depth; `full` or `0` for a full clone |

`PAT` is handed to git via `GIT_CONFIG_*`/`http.extraheader`, so it never appears
in the process argument list. `ALLOWED_HOSTS` values must match the `Host`
header, e.g. `mcp.example.com,mcp.example.com:*` to cover both with and without
a port.

## Run locally

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt

PORT=8080 GIT_HOST=github.com CLONE_ROOT=./repos python3 mcp_git_server.py
```

For an authenticated clone:

```sh
PORT=8080 PAT=ghp_xxxxxxxxxxxx python3 mcp_git_server.py
```

## Call the tool

With the MCP Python SDK client:

```python
import asyncio
from mcp import Client

async def main() -> None:
    async with Client("http://localhost:8080/mcp") as client:
        tools = await client.list_tools()
        print([t.name for t in tools.tools])
        result = await client.call_tool(
            "clone_repository", {"repo_name": "octocat/Hello-World"}
        )
        print(result.content[0].text)

asyncio.run(main())
```

Registering it with a host that supports HTTP transport, e.g. Claude Code:

```sh
claude mcp add --transport http git-clone http://localhost:8080/mcp
```

Raw JSON-RPC works too, but requires the `initialize` handshake and echoing the
returned `Mcp-Session-Id` (and `MCP-Protocol-Version`) on later requests. Use the
protocol version your client supports:

```sh
curl -sS -D - -X POST http://localhost:8080/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{
        "protocolVersion":"2025-06-18","capabilities":{},
        "clientInfo":{"name":"curl","version":"1"}}}'
```

## Docker

```sh
docker build -t mcp-git-server .
docker run --rm -p 8080:8080 \
  -e PAT=ghp_xxxxxxxxxxxx \
  -v repos:/data/repos \
  mcp-git-server
```

The image runs as uid 10001, contains only `python:3.12-slim` + `git` +
`ca-certificates`, and has a `HEALTHCHECK` against `/health`.

## Compose snippet

`compose.yaml` in this directory can be used as-is or merged into an existing
stack. `PAT` comes from your shell environment (or a `.env` file):

```sh
export PAT=ghp_xxxxxxxxxxxx
docker compose up -d --build
curl -s http://localhost:8080/health   # {"status":"ok"}
```

Set `ALLOWED_HOSTS` before exposing the port beyond localhost.

## Using the skill

`Skills.md` documents the trigger conditions, tool contract, result handling and
error responses so an agent knows what to do when a user asks for a clone.
Rename it to `SKILL.md` if your skill loader expects that filename.

## Notes

- Cloning an existing repository returns its path instead of failing, so agent
  retries are idempotent.
- A full clone can be requested with `CLONE_DEPTH=full`.
- `GET /health` is a custom, non-MCP route (standard practice for probes).
