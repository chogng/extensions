# Example MCP

This template registers a remote MCP endpoint. For a local MCP, use `"transport": "stdio"`, set
`command` to an executable path inside the package, and optionally declare `args`.

Copy the sibling catalog to `catalog/mcp/<name>/<version>.json` and this payload to
`src/mcp/<name>/<version>/`.
