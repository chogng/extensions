# Plugin Starter

`marketplace/plugin-starter` provides a Skill for creating Marketplace Plugins. A Plugin is a bundle
of operational capabilities a compatible host can activate, such as Skills, MCP servers,
connectors, or executables. It is not a generic container for themes or language assets.

Use it when creating a new Plugin or standardizing an existing Plugin submission. The bundled
template starts with one Skill capability. Files under that Skill, including its copyable template,
are supporting payload files rather than independent Marketplace capabilities.

The Skill package requests no workspace, network, or process permission and no credentials. Creating
files still uses the workspace authority the user has separately granted to their host; installation
does not grant additional runtime authority.

## Package identity

- Package: `marketplace/plugin-starter`
- Version: `1.0.0`
- Skill: `plugin-starter`
- License: MIT
