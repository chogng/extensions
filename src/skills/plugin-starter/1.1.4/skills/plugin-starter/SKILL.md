---
name: plugin-starter
description: Scaffold, update, or review a versioned Extensions Marketplace plugin with a connector or MCP server, an Agent Plugins 1.0 manifest, and optional bundled Skills.
---

# Prepare a Marketplace plugin

Identify the integration, publisher, provenance, license, target windows and required access.
A Plugin needs a real `connector` or `mcp` capability. For a standalone workflow use the
Skill template instead.

## Prepare the release

Copy the contents of [the template](assets/plugin-template/package/) to
`src/plugins/<name>/<version>/`. For updates, copy the last non-revoked version instead.
Choose an unused SemVer and match `name` and `version` in the root `plugin.json`.
Keep all published files unchanged. Never reuse a revoked version.

## Fill in plugin.json

Set `author.name` and the English `description`. Remove the sample homepage or supply an
HTTPS URL without credentials or fragments. Set registry fields in
`extensions["io.github.chogng.extensions"]`. Choose the publisher and set `source` to
`official` or `thirdParty`. Set `displayName`, `updatedAt` and `uiTargets`.

Official plugins need a `translations.zh-CN` summary and both `en` and `zh-CN` entries
in `overview`. Keep summaries within 120 characters. Each overview should describe a task
in up to 4096 UTF-8 bytes. For an English-only third-party listing, omit both maps.

Declare connectors in the registry's `capabilities`. Put MCP servers in the package
root `mcp.json` under `mcpServers` and managed runtime locks in the registry's
`mcpRuntimes` keyed by server ID. Place Skills under `skills/<id>/SKILL.md`.

## Replace the example files

Use lowercase kebab-case capability IDs and package-relative paths. Remove unused sample
workflows and their declarations. Give each executable a `direct` or `node` runtime.
For an upstream MCP launcher, pin the exact version and document the runtime, package
manager, first-run network access and cache behavior.

Follow the [template README](assets/plugin-template/package/README.md) for artwork.
Put the license terms in `LICENSE` at the package root. Document usage, permissions,
network destinations and side effects in `README.md`. Keep credentials, consumer adapters
and product-specific manifests out of the package. Use regular files and directories only.

## Verify in the registry checkout

Run the checks in `CONTRIBUTING.md`. Use `cargo run --locked -p marketplace-tool -- validate-changed . origin/main`
to check new manifests and payloads, including uncommitted changes. After committing,
run `cargo run --locked -p marketplace-tool -- check-history . origin/main` against the
actual base ref. Use `cargo run --locked -p marketplace-tool -- validate .` for full validation.
