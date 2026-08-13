# MCP sources

MCP packages install one local or remote MCP integration. Local packages reference a bundled stdio
command; remote packages register an HTTP endpoint. Start from `templates/mcp/`.

For an authoritative MCP already published in a public runtime registry, prefer a small packaged
launcher plus installation guidance over vendoring the upstream dependency tree. Pin an exact
upstream version, never a moving tag such as `latest`, and document first-run network and runtime
requirements. Bundle the full runtime only when offline or self-contained execution is required.

Current browser integrations:

- `playwright-mcp`: accessibility-tree-driven browser automation through Microsoft Playwright MCP.
- `chrome-devtools-mcp`: Chrome automation, debugging, network inspection, and performance tooling.
