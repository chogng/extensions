# Language discovery

Language catalog records declare their supported language IDs, aliases, file extensions, and LSP
availability in `languages[]`. The publisher aggregates these declarations into the signed
`marketplace/languages/index.json`.

One Language package may appear under several language IDs in the generated index, but its payload
is stored only once:

```text
src/languages/<package>/<version>/
catalog/languages/<package>/<version>.json
```

Only `packageType: "language"` records contribute to the index. Contributors do not edit the
generated index manually.
