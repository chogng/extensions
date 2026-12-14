# Example MCP

This template registers a remote MCP endpoint. For a local MCP, use `"type": "stdio"` in `mcp.json`, set
`command` to a packaged executable such as `./server/start`, and optionally declare `args`.

If an authoritative upstream MCP is already published in a public runtime registry, prefer a small
packaged launcher that requests an exact version rather than vendoring its dependency tree. Document
the runtime and first-run network requirements, and never use a moving version such as `latest`.

Copy this directory to
`src/mcp/<name>/<version>/`.
