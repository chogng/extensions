# Example Language

This payload contains static language metadata, grammar, and snippets under `language/`.

An LSP-enabled Language package additionally includes an executable under `server/`. In a catalog
manifest using `schemaVersion: 2`, each applicable language names that executable capability through
`languageServer`, and the capability declares how consumers launch it:

```json
{
  "languages": [{ "id": "example", "languageServer": "example-language-server" }],
  "capabilities": [
    {
      "kind": "executable",
      "id": "example-language-server",
      "path": "server/example-language-server",
      "runtime": "node"
    }
  ]
}
```

Use `runtime: "node"` when the runtime contract requires Node.js. Use `runtime: "direct"` for a
self-launching packaged executable. Products consume installed language capabilities through their
local Marketplace Manager; do not add product-specific launch manifests or consumer
adapters.
