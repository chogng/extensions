# Example MCP

This template registers a remote MCP endpoint. For a local MCP, use `"transport": "stdio"`, set
`command` to an executable path inside the package, and optionally declare `args`.

If an authoritative upstream MCP is already published in a public runtime registry, prefer a small
packaged launcher that requests an exact version rather than vendoring its dependency tree. Document
the runtime and first-run network requirements, and never use a moving version such as `latest`.

Copy the sibling catalog to `catalog/mcp/<name>/<version>.json` and this payload to
`src/mcp/<name>/<version>/`.
