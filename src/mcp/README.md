# MCP sources

MCP packages install one local or remote MCP integration. Local packages reference a bundled stdio
command; remote packages register an HTTP endpoint. Start from `templates/mcp/`.

Current browser integrations:

- `playwright-mcp`: accessibility-tree-driven browser automation through Microsoft Playwright MCP.
- `chrome-devtools-mcp`: Chrome automation, debugging, network inspection, and performance tooling.
