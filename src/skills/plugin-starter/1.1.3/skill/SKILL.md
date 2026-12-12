---
name: plugin-starter
description: Scaffold, update, or review a versioned Extensions Marketplace plugin with a connector or MCP server, a schema 2 catalog manifest, and optional bundled Skills.
---

# Prepare a Marketplace plugin

Identify the integration, publisher, provenance, license, target windows and required access.
A Plugin needs a real `connector` or `mcp` capability. For a standalone workflow use the
Skill template instead.

## Prepare the release

- For a new plugin, use `templates/plugin/` in the registry checkout or the bundled
  [template](assets/plugin-template/) when working outside it. Copy `catalog.json` to
  `catalog/plugins/<name>/<version>.json` and the **contents** of `package/` to
  `src/plugins/<name>/<version>/`.
- For an update, start from the latest non-revoked release's manifest and payload.
  Choose an unused SemVer and update both paths and the manifest version, even for
  copy-only changes. Remove the legacy `license` field from the new manifest.
  Preserve published files and never reuse a revoked version.
- For a review, check the pair against the same rules and report discrepancies.

## Fill in the version manifest

Use schema 2, `packageType: "plugin"`, `id: "<publisher>/<name>"` and the intended
`uiTargets` (`ide`, `agents` or both). Check the publisher against the registry policy.
Set `source` to `official` or `thirdParty`. Neither publisher nor source adds a directory.

Keep all Marketplace text and display options in this manifest. The publisher generates
signed metadata and website data from it.

- New official plugin versions require both `en` and `zh-CN` in `description` and `overview`.
- For an English-only third-party summary, use a string `description` and omit `overview`.
  Otherwise follow the [localized example](assets/plugin-template/catalog.json). Use the
  same locale keys in both maps, including `en`. Per language, write a single-line summary
  of up to 120 characters and a distinct task-oriented overview of up to 4096 UTF-8 bytes.
- Replace the example `homepage` with a credential-free HTTPS URL without a fragment or
  remove it. Set `showDownloadCount` to `false` only to hide the count.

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
