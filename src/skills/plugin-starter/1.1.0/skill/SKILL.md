---
name: plugin-starter
description: Create or update a Marketplace plugin with a connector or MCP server, optional Skills, package icon, catalog and license. Use for scaffolding or reviewing versioned plugin submissions.
---

# Create a Marketplace plugin

1. Confirm the integration, publisher, license, intended windows, permission needs and network
   destinations. A plugin must expose a real connector or MCP server. Use a standalone Skill
   package for instructions alone.
2. For a new package start with `assets/plugin-template/`. For an update copy the last payload
   and catalog to a fresh SemVer version. Preserve every published version.
3. Put `catalog.json` at `catalog/plugins/<name>/<version>.json` and the remaining files at
   `src/plugins/<name>/<version>/`. Use schema 2, `packageType` of `plugin`, ID
   `<publisher>/<name>`, source `official` or `thirdParty`, and the appropriate `uiTargets`.
   Omit consumer adapters and product-native manifests.
4. Replace example capabilities and workflows. Keep capability IDs lowercase kebab-case,
   paths package-relative, and executable runtimes explicit. Include no credentials.
5. Replace the sample icon and notice. For a brand, use its approved SVG and preserve the
   original paths and proportions. For an unbranded integration, use an original or licensed
   symbol. Record the source and any required notices in `assets/NOTICE.txt`. Keep the background
   transparent in `assets/icon.svg`. Set the optional top-level catalog field
   `icon` to this package-relative path. Use a square `viewBox`, simple paths, groups, rectangles
   or circles and literal hex colors. Keep the file within 64 KiB. Avoid styles, external resources,
   scripts and animation. Check readability on light and dark backgrounds at 32 and 48 pixels.
   Omit the sample files and icon field when artwork is unavailable.
   Icons need no capability.
6. Explain the workflow and permissions in README.md, update LICENSE and ensure the package
   contains only regular files and directories. Run `cargo run --locked -p marketplace-tool -- validate .`
   from the registry root. The publisher derives the signed image from the ZIP automatically.
