## Plugin

- A Plugin represents a complete product integration such as GitHub or Linear.
- It must declare at least one `connector` or `mcp` capability and may include Skills.
- A Skill-only package is not a Plugin.

## Skill

- Supporting files inside `skill/`, including `assets/`, are part of the Skill.

## MCP

- MCP may use a packaged stdio command or a remote HTTP endpoint.

## Language

- Use `"packageType": "language"` and declare at least one entry in `languages[]`.
- Expose `language/` as an `asset` capability.
- If any `languages[].lsp` is `true`, expose an executable below `server/`.
- One package may support multiple languages; do not duplicate it per language.

## Theme

- Expose `theme/` as an `asset` capability and include `theme/package.json`.
- Start from `templates/theme/`.

## Shared rules

- Every catalog manifest declares `source` as `official` or `thirdParty`. This is provenance, not publisher identity or a directory level.
- Published payload directories and catalog manifests are immutable.
- Keep the ZIP target path `packages/<publisher>/<package>/<version>.zip`.
- The publisher validates, archives, signs, and revokes packages; it does not install or run them.
- Preserve unrelated worktree changes.
- Validate changes with formatting, workspace tests, Clippy, and
  `cargo run --locked -p marketplace-tool -- validate .`.
