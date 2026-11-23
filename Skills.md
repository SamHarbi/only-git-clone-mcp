---
name: git-clone
description: Clone a git repository with the mcp-git-server `clone_repository` tool whenever the user asks to clone, fetch, download, check out, or pull down a repository. Handles public and private repositories; the access token is configured on the server, never by the agent.
---

# Cloning repositories with mcp-git-server

This skill explains how an agent should satisfy a "clone this repo" request using
the `mcp-git-server` MCP server. The server runs separately (container or local
process) and exposes exactly one MCP tool: `clone_repository`.

## When to use it

Use the tool when the user asks for any of the following:

- "clone `owner/repo`"
- "fetch / download the source of `owner/repo`"
- "check out `owner/repo` so you can inspect it"
- "grab the repo at github.com/owner/repo"
- any task that needs the repository contents on disk before you can read files,
  run tests, or make edits

Do **not** use it to:

- clone via a raw shell command (`git clone ...`) when this server is available —
  the tool is the intended path
- clone a specific branch, tag, or subdirectory (not supported; the tool clones
  the default branch)
- clone from a host other than the one the server is configured for with
  `GIT_HOST` (default `github.com`)

## Tool contract

Server info: `mcp-git-server` v1.0.0, transport Streamable HTTP at `POST /mcp`
(or stdio, if `TRANSPORT=stdio`), health at `GET /health`.

| Field | Value |
| --- | --- |
| Tool name | `clone_repository` |
| Input | `repo_name` (string, required) |
| Input format | `owner/name`, e.g. `modelcontextprotocol/python-sdk` |
| Output | Text: the destination path, or a note that it was already cloned |
| Idempotent | Yes — calling twice returns the existing path, not an error |

The tool clones into `CLONE_ROOT` (container default `/data/repos`) as
`<CLONE_ROOT>/<owner>/<name>` and uses a shallow clone (`CLONE_DEPTH=1` by
default).

## How to call it

Arguments are passed exactly as declared, no URL wrapping:

```json
{
  "name": "clone_repository",
  "arguments": {
    "repo_name": "octocat/Hello-World"
  }
}
```

With the MCP Python SDK client:

```python
from mcp import Client

async with Client("http://localhost:8080/mcp") as client:
    result = await client.call_tool(
        "clone_repository", {"repo_name": "octocat/Hello-World"}
    )
    print(result.content[0].text)
    # Cloned octocat/Hello-World from github.com to /data/repos/octocat/Hello-World
```

Raw JSON-RPC over Streamable HTTP (after the `initialize` handshake and with the
returned `Mcp-Session-Id` header):

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "clone_repository",
    "arguments": { "repo_name": "octocat/Hello-World" }
  }
}
```

## What to tell the user

1. Pass only `owner/name`. If the user gives a full URL such as
   `https://github.com/octocat/Hello-World`, strip it down to
   `octocat/Hello-World` before calling.
2. After a successful call, report the returned path so the user knows where the
   code landed.
3. You can then read files from that path using your normal file tools.

## Errors and how to react

Failures come back as a tool result with `isError: true` and a text message.

| Message contains | Meaning | What to do |
| --- | --- | --- |
| `repo_name must look like 'owner/name'` | Malformed identifier | Fix the argument and retry once |
| `git clone failed: ... not found` / `Authentication failed` | Repo missing or token lacks access | Ask the user to verify the repo name and that the server's `PAT` can read it |
| `git clone failed: ...` (other) | Network or git error | Report the message; retry once only on transient network errors |
| `timed out after Ns` | Clone exceeded `CLONE_TIMEOUT` | Report it; the partial clone was cleaned up |
| `git binary not found` | Server misconfigured | Report; the operator must fix `GIT_BINARY` |

Never put a token, password, or URL credentials into `repo_name`, and never ask
the user for a token — the server holds the `PAT`.

## Operator notes

- Public repos work with no `PAT`; private repos need one that can read them.
- The token is passed to git via `GIT_CONFIG_*`/`http.extraheader`, so it does
  not appear in process arguments.
- If the server is reachable from other machines, set `ALLOWED_HOSTS` (and
  optionally `ALLOWED_ORIGINS`) so the SDK enables DNS-rebinding protection, and
  put authentication in front of `/mcp`.
