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

Use `runtime: "node"` when the consumer must provide Node.js. Use `runtime: "direct"` for a
self-launching packaged executable. Optional product-specific metadata belongs in
`.marketplace/consumers/<consumer>.json`; generic LSP launch metadata does not.
