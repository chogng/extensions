# Example Integration Plugin

Copy this directory to `src/plugins/<name>/<version>/` and edit `plugin.json`.
Add connectors to `extensions["io.github.chogng.extensions"].capabilities`.
Replace the example server in `mcp.json` or remove that file for a connector-only plugin.
For an MCP-only plugin, remove `connectors/` and the registry extension's `capabilities` array.
Replace or remove the connector-based sample Skill under `skills/example-workflow/`.
Replace the sample license. The root `description` supplies the English summary.
Use `translations` for additional summaries and `overview` for the matching details including English.

Replace the sample SVG and its notice in `assets/` with your artwork and attribution.
For brand icons, use an approved vector and preserve its paths and proportions.
Keep `icon.svg` transparent with a square `viewBox`. Use simple paths,
groups, circles or rectangles with literal hex colors and no scripts, styles or references.
Keep it within 64 KiB. To omit artwork, remove the example files and the catalog's `icon` field.

Replace these instructions with usage examples, setup, required access and side effects.
