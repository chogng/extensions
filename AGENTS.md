# Marketplace repository rules

This repository is product-independent. Do not make its schemas, templates, tooling, or CI depend
on a specific consumer product.

Keep the five package families separate:

## Plugin

```text
src/plugins/<package>/<version>/
catalog/plugins/<package>/<version>.json
```

- Use `"packageType": "plugin"`.
- A Plugin represents a complete product integration such as GitHub or Linear.
- It must declare at least one `connector` or `mcp` capability and may include Skills.
- A Skill-only package is not a Plugin.
- Start from `templates/plugin/`.

## Skill

```text
src/skills/<package>/<version>/
catalog/skills/<package>/<version>.json
```

- Use `"packageType": "skill"` and declare exactly one `skill` capability at `skill/`.
- Supporting files inside `skill/`, including `assets/`, are part of the Skill.
- Start from `templates/skill/`.

## MCP

```text
src/mcp/<package>/<version>/
catalog/mcp/<package>/<version>.json
```

- Use `"packageType": "mcp"` and declare exactly one `mcp` capability at `mcp/package.json`.
- MCP may use a packaged stdio command or a remote HTTP endpoint.
- Start from `templates/mcp/`.

## Language

```text
src/languages/<package>/<version>/
catalog/languages/<package>/<version>.json
```

- Use `"packageType": "language"` and declare at least one entry in `languages[]`.
- Expose `language/` as an `asset` capability.
- If any `languages[].lsp` is `true`, expose an executable below `server/`.
- One package may support multiple languages; do not duplicate it per language.
- Start from `templates/language/`.

## Theme

```text
src/themes/<package>/<version>/
catalog/themes/<package>/<version>.json
```

- Use `"packageType": "theme"`.
- Expose `theme/` as an `asset` capability and include `theme/package.json`.
- Start from `templates/theme/`.

## Shared rules

- Every catalog manifest declares `source` as `official` or `thirdParty`. This is provenance, not
  publisher identity or a directory level.
- Published payload directories and catalog manifests are immutable.
- Keep the ZIP target path `packages/<publisher>/<package>/<version>.zip`.
- The publisher validates, archives, signs, and revokes packages; it does not install or run them.
- Preserve unrelated worktree changes.
- Validate changes with formatting, workspace tests, Clippy, and
  `cargo run --locked -p marketplace-tool -- validate .`.
