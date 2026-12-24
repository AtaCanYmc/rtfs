# MCP in production

Run `rtfs mcp` for one person on a laptop, or host it for a team. The two cases have different risks, so the server changes its defaults with the address it binds to.

[![MCP transport and filesystem settings control access, and per-request budgets constrain returned screenplay context.](diagrams/mcp-boundaries.svg)](diagrams/mcp-boundaries.html)

## Run it locally

The default transport is `stdio`. The client starts the server as a child process and no port opens.

```json
{
  "mcpServers": {
    "rtfs": {
      "command": "uvx",
      "args": [
        "--python", "3.12",
        "--from", "pyrtfs[mcp]",
        "rtfs", "mcp",
        "--allowed-root", "/Users/you/Scripts"
      ]
    }
  }
}
```

Without `--allowed-root`, the local tools can read any supported script file that your user account can read. Repeat the option for more folders, or set `RTFS_MCP_ALLOWED_ROOTS` to a list separated by your system's path separator. Paths are resolved first, so a symlink cannot lead out of an allowed folder.

## Host it

```bash
export RTFS_API_KEYS="$(openssl rand -hex 32)"
rtfs mcp --transport streamable-http --host 0.0.0.0 --port 8001 --cache-url redis://localhost:6379/0
```

Clients connect to `http://<host>:8001/mcp` and send the key as `Authorization: Bearer <key>` or `X-API-Key: <key>`:

```json
{
  "mcpServers": {
    "rtfs": {
      "url": "https://mcp.example.com/mcp",
      "headers": { "Authorization": "Bearer <key>" }
    }
  }
}
```

`RTFS_API_KEYS` takes a comma-separated list, so each team can have its own key. To revoke one, remove it and restart the server. The HTTP API reads the same variable.

**Without `RTFS_API_KEYS`, the server accepts every request.** It prints a warning when it starts that way on a public address.

The server speaks plain HTTP, so keys are readable on the network. Put it behind a reverse proxy that terminates TLS, and do not let anyone reach the port directly. The server has no rate limit and does not support OAuth. If you need either, configure it in the proxy.

| Bind address | Local file tools | Accepted `Host` header |
| :--- | :--- | :--- |
| `127.0.0.1`, `localhost`, `::1` | On, unless you pass `--read-only` | Loopback names only |
| Any other address | Off | Any |

Two consequences for a proxy on the same machine:

- If the server binds to loopback, it counts as local. Pass `--read-only`, or anyone the proxy lets through can reach the local file tools.
- A loopback server answers `421 Invalid Host header` when the proxy forwards the public host name. Make the proxy send `Host: 127.0.0.1:8001`.

`sse` is available for older clients. Prefer `streamable-http` for new ones.

## What read-only removes

`--read-only` does not register the tools that can open a local path, and it refuses local paths passed to any other tool or resource. The [MCP reference](reference/mcp.md) marks each tool. The inline tools, such as `parse_content_v2` and `diff_v2`, stay available because they work on content in the request.

## Response limits

| Limit | Value |
| :--- | :--- |
| Scenes per `get_scenes` or `search_scenes_semantic` call | 10 |
| Bytes per `get_scenes_paginated` page | 65,536 |

`get_scenes_paginated` returns `next_cursor` and `has_more`, and sets `truncated` when a page hits the byte limit. Agents should call `get_script_overview` first and then request only the scenes they need.

## Check a deployment

```bash
curl -s https://mcp.example.com/mcp \
  -H "Authorization: Bearer $RTFS_API_KEYS" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"check","version":"0"}}}'
```

A healthy server answers `200` with its name and capabilities. Run it again without the `Authorization` header: it must answer `401`. If you set several keys, send one of them, not the whole list.

The `mcp` extra pins `mcp` below version 2, because 2.x moved the server module that `rtfs` imports.
