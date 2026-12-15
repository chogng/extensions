# CSS Language Support

This package contributes language metadata, TextMate grammars, and snippets for CSS, SCSS, and
Less. Its language server is built on the MIT-licensed `vscode-css-languageservice` 6.3.10 and
`vscode-languageserver` 10.1.0 libraries, bundled with their production npm dependencies.

The portable server entry point is `server/css-language-server`. It selects LSP over stdio when the
consumer does not provide an explicit transport argument. A Node.js runtime must be supplied by the
consumer; installing, enabling, granting permissions to, and launching the server remain consumer
responsibilities.

Dependency versions and integrity hashes are pinned in `server/runtime/package-lock.json`.
The grammars are pinned to Microsoft VS Code revision
`b5e1c2c740a53064d85abae08a4588121b6e7b58`.
