# YAML Language Support

The IDE and Agent Window share this plugin. It provides YAML language metadata, a TextMate
grammar, snippets, and the MIT-licensed `yaml-language-server` 1.24.0 with its
production npm dependencies.

The portable server entry point is `server/yaml-language-server`. It selects LSP over stdio when
the consumer does not provide an explicit transport argument. A Node.js runtime must be supplied by
the consumer; installing, enabling, granting permissions to, and launching the server remain
consumer responsibilities.

Dependency versions and integrity hashes are pinned in `server/runtime/package-lock.json`.
The grammar is pinned to Red Hat's VS Code YAML revision
`939c313604c1889215c32654ace41ee5e060c236`.
