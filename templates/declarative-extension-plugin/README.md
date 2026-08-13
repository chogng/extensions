# Declarative Extension Plugin template

Copy this directory to `plugins/<publisher>/<name>/<version>/`, then update both the outer Zeta
Plugin manifest and the nested static Extension `package.json`. Their versions should move
together so the Marketplace package remains easy to audit.

`declarativeExtensions[]` is permission-free static data. It is intentionally different from the
executable `editorExtensions[]` contribution and must not declare a process entrypoint.
