# Language sources

Language packages provide static language metadata, grammars, snippets, and optionally an LSP
executable. Each version has one payload and one catalog record:

```text
src/languages/<package>/<version>/
catalog/languages/<package>/<version>.json
```

Static assets live below `language/`. Optional LSP executables live below `server/`. New catalog
manifests map each LSP-enabled language to an executable capability through `languageServer`; the
capability declares a `direct` or `node` runtime. Marketplace validates, signs, and distributes the
package but does not provide runtimes or execute it.
