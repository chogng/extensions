# Language discovery

Language catalog records declare their supported language IDs, aliases, file extensions, and LSP
entrypoints in `languages[]`. The publisher aggregates these declarations into the signed
`marketplace/languages/index.json`.

The generated index uses `schemaVersion: 2`. Each package reference keeps the `lsp` discovery flag
and, for schema 2 packages, includes `languageServer`, the ID of an executable capability in that
package's signed catalog manifest. The capability supplies its package-relative path and `direct`
or `node` runtime. A consumer therefore resolves the server without inspecting scripts or npm
layout.

One plugin may appear under several language IDs in the generated index, but its payload
is stored only once:

```text
src/plugins/<package>/<version>/plugin.json
```

Listed, unrevoked plugins exposing the `language/` asset contribute to the index. Contributors do not edit the
generated index manually.
