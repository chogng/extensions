# Package sources

This directory contains the immutable payloads that the Marketplace validates, archives, and
publishes. Keep each package under its family root:

```text
src/<plugins|skills|mcp|languages|themes|localizations>/<package>/<version>/
```

Each version has one matching manifest at
`catalog/<plugins|skills|mcp|languages|themes|localizations>/<package>/<version>.json`.
