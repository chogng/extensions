## Plugin

- Publish integrations and declarative assets as `plugin` releases in `src/plugins/`.
- A Plugin must provide a connector, MCP server, CLI command or supported asset. It may include Skills.
- Each asset exposes one of `theme/`, `language/`, `editor/` or `localization/` with its own `package.json`.
  Multiple asset roots can coexist. A localization asset requires exactly one matching `localizations[]` entry.
- A Skill-only package is not a Plugin.
- CLI entrypoints belong under `cli/` and require an explicit `node` or `direct` runtime.

### MCP servers in Plugins

- Publish MCP servers only in Plugins, including single-server integrations.
- MCP may use a packaged stdio command or a remote HTTPS endpoint.
- When an authoritative upstream MCP is published in a public runtime registry, prefer a thin
  packaged launcher and usage guidance instead of vendoring the upstream dependency tree.
- Thin launchers must pin an exact upstream version, must not use moving tags such as `latest`, and
  must document runtime, package-manager, first-run network, and cache requirements.
- Bundle the full upstream runtime only when the package explicitly requires offline or fully
  self-contained execution.

## Skill

- Supporting files inside `skills/<name>/`, including `assets/`, are part of the Skill.
- A Skill package must expose `skills/<name>/SKILL.md`; its contents and frontmatter are consumer-defined
  and are not interpreted by the Marketplace validator.
- Keep Skill authoring conventions in templates and guidance rather than enforcing them as package
  integrity rules.

## Language

- Use `"type": "plugin"` and declare at least one entry in `languages[]`.
- Expose `language/` as an `asset` capability.
- An LSP-enabled language declares `languageServer` with the ID of an executable capability below `server/`.
- Every executable declares `runtime: "direct"` or `runtime: "node"`.
- One package may support multiple languages; do not duplicate it per language.

## Theme

- Expose `theme/` as an `asset` capability and include `theme/package.json`.

## Shared rules

- Use Agent Plugins 1.1.0 in `src/plugins/<name>/<version>/plugin.json`. Declare MCP transports in the adjacent `mcp.json`.
  Use `extensions` only for nonstandard settings. The publisher derives ownership from
  `policy/plugin-owners.json` and supplies the update date. Use English strings for `description`, `displayName` and server preview copy. Official plugins require `author`.
- Keep archived releases downloadable at their original addresses.
  Use `check-history` against the base revision to check committed releases.
- Published payload directories and catalog manifests cannot be overwritten. A published version may be
  removed only after adding its exact append-only revocation tombstone; removed identities cannot be reused.
- Derive the ZIP target path from the manifest identity as
  `packages/<manifest-id>/<version>.zip`; do not add publisher as a source or catalog directory
  level.
- The publisher validates, archives, signs, and revokes packages; it does not install or run them.
- Preserve unrelated worktree changes.
- Validate changes with formatting, workspace tests, Clippy, and
  `cargo run --locked -p marketplace-tool -- validate .`.

## Consumer boundary

- This repository is a remote signed registry and static distribution. It does not own a product's
  local Marketplace Manager, installation database, leases, activation state, or package cache.
- Consumers access published catalog and package targets over HTTPS/TUF. They must pin a trusted
  root, verify metadata and targets, enforce revocations, and keep local paths private from UI/RPC.
- Product-local Managers own download materialization, persistence, update, deferred removal,
  capability acquisition, and opaque resource access. Products additionally own permission,
  authentication, activation, execution, and deactivation.
- Do not add a consumer-specific Manager process, JSONL service, deployment document, local store,
  or product crate to this repository. The remote contract is the signed distribution format.
- `.marketplace/consumers/*` and product-native package manifests are legacy transition details for
  already-published compatibility, not deprecated public APIs and not valid structures for new packages.
