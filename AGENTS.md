## Plugin

- A Plugin represents a complete product integration such as GitHub or Linear.
- It must declare at least one `connector` or `mcp` capability and may include Skills.
- A Skill-only package is not a Plugin.

## Skill

- Supporting files inside `skill/`, including `assets/`, are part of the Skill.
- A Skill package must expose `skill/SKILL.md`; its contents and frontmatter are consumer-defined
  and are not interpreted by the Marketplace validator.
- Keep Skill authoring conventions in templates and guidance rather than enforcing them as package
  integrity rules.

## MCP

- MCP may use a packaged stdio command or a remote HTTP endpoint.
- When an authoritative upstream MCP is published in a public runtime registry, prefer a thin
  packaged launcher and usage guidance instead of vendoring the upstream dependency tree.
- Thin launchers must pin an exact upstream version, must not use moving tags such as `latest`, and
  must document runtime, package-manager, first-run network, and cache requirements.
- Bundle the full upstream runtime only when the package explicitly requires offline or fully
  self-contained execution.

## Language

- Use `"packageType": "language"` and declare at least one entry in `languages[]`.
- Expose `language/` as an `asset` capability.
- New manifests use `schemaVersion: 2`. An LSP-enabled language declares `languageServer` with the
  ID of an executable capability below `server/`.
- Every schema 2 executable declares `runtime: "direct"` or `runtime: "node"`.
- One package may support multiple languages; do not duplicate it per language.

## Theme

- Expose `theme/` as an `asset` capability and include `theme/package.json`.
- Start from `templates/theme/`.

## Shared rules

- Author new catalog manifests with `schemaVersion: 2`; schema 1 remains supported for
  already-published packages.
- Every catalog manifest declares `source` as `official` or `thirdParty`. This is provenance, not publisher identity or a directory level.
- Keep Marketplace copy and website options in the version manifest at
  `catalog/<family>/<name>/<version>.json`. The publisher generates the signed metadata and web catalog.
- New official Plugin versions require matching `description` and `overview` maps with `en` and `zh-CN`.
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
  already-published compatibility, not deprecated public APIs and not valid structures for new
  schema 2 packages.
