# Plugin Starter

`chogng/plugin-starter` adds a focused authoring workflow and a copyable package template for Zeta
Plugins. It keeps manifest identity, contribution paths, Skill metadata, permissions, credential slots,
and Marketplace source layout aligned before validation.

Use it when creating a new Plugin or standardizing an existing package for Marketplace submission. The
bundled template starts with one Skills contribution and can be reduced or extended to match the real
capabilities of the package.

The Plugin requests no workspace, network, or process permission and no credentials. Creating files
still uses the workspace authority the user has separately granted to Zeta; installation of this Plugin
does not grant additional runtime authority.

## Package identity

- Plugin: `chogng/plugin-starter`
- Version: `0.1.0`
- Skill: `plugin-starter`
- Asset: `plugin-template`
- License: MIT
