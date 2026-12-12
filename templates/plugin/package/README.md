# Example Integration Plugin

Copy the sibling `catalog.json` to `catalog/plugins/<name>/<version>.json` and the contents of
`package/` to `src/plugins/<name>/<version>/`. Replace the example connector with a real
connector or MCP server. Keep bundled Skills only when the integration uses them.
Remove unused files and matching capability declarations. Omit consumer adapters.
Replace the sample `LICENSE` file with the license text for your plugin.

Keep the Marketplace copy and display settings in the version manifest. New official plugin
versions need both `en` and `zh-CN` in `description` and `overview`. Use matching language
tags, including `en`, for all localized copy. For an English-only third-party summary, use
a string `description` and omit `overview`. Replace or remove the example HTTPS `homepage`.
Set `showDownloadCount` to `false` to hide the count on the website.

Replace the sample SVG and its notice in `assets/` with your artwork and attribution.
For brand icons, use an approved vector and preserve its paths and proportions.
Keep `icon.svg` transparent with a square `viewBox`. Use simple paths,
groups, circles or rectangles with literal hex colors and no scripts, styles or references.
Keep it within 64 KiB. To omit artwork, remove the example files and the catalog's `icon` field.

Replace these instructions with usage examples, setup, required access and side effects.
