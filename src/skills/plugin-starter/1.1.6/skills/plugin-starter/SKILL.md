---
name: plugin-starter
description: Scaffold, update, or review a versioned Extensions Marketplace plugin with MCP services, connectors and optional bundled Skills.
---

# Prepare a Marketplace plugin

Identify the plugin ID, developer, license, supported windows and access needed.
Use the bundled [source manifest](assets/plugin-template/package/plugin.json).
See the [developer guide](https://chogng.github.io/extensions/docs/plugin/) for examples and
the [MCP guide](https://chogng.github.io/extensions/docs/mcp/) for runtime locks and offline dependencies.
For a new plugin copy only the [package directory](assets/plugin-template/package/) into
`src/plugins/<id>/<version>/`. For updates, start from the newest non-revoked release.
Preserve the existing ID and registered owner. The publisher supplies provenance and update dates. New IDs require registration
in `policy/plugin-owners.json`. Leave published payloads and revoked version numbers untouched.

Keep the listing, permissions and server definitions together in the source `plugin.json`.
Use the service fields at the root for one server and `servers` for multiple named services.
Set `auth` per service and never include secret values. List public MCP names in `tools`.
Use an empty list for dynamic discovery. The publisher generates standard manifests,
MCP configuration and connector descriptors in the ZIP.

Replace the sample license, artwork and URLs. Document usage, network destinations,
runtime requirements and side effects in the package README. Remove unused workflows.
For upstream launchers pin the exact dependency and document the package manager,
first-run download and caching behavior.

## Verify in the registry checkout

Run the [submission checks](https://chogng.github.io/extensions/docs/contributing/) in `CONTRIBUTING.md`. Use `cargo run --locked -p marketplace-tool -- validate-changed . origin/main`
to check new manifests and payloads, including uncommitted changes. After committing,
run `cargo run --locked -p marketplace-tool -- check-history . origin/main` against the
actual base ref. Use `cargo run --locked -p marketplace-tool -- validate .` for full validation.
