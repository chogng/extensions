# Example Integration Plugin

This template represents a complete product integration such as GitHub or Linear. Its Connector is
the integration boundary; optional Skills provide workflows built on that integration.

Copy the sibling catalog to `catalog/plugins/<name>/<version>.json` and this payload to
`src/plugins/<name>/<version>/`. Replace the example Connector with real, documented integration
metadata. Products consume installed capabilities through their local Marketplace Manager;
do not add product-specific manifests or consumer adapters.

Put the short `description`, task-oriented `overview` and optional `homepage` in the same catalog.
Use the same locales in both text fields, including English. For an English-only summary without
an overview, use a string for `description` and omit `overview`. New official plugins require both
fields in English and Simplified Chinese. Keep full instructions in this README.

Replace the sample SVG and its notice in `assets/` with your artwork and attribution.
For brand icons, use an approved vector and preserve its paths and proportions.
Keep `icon.svg` transparent with a square `viewBox`. Use simple paths,
groups, circles or rectangles with literal hex colors and no scripts, styles or references.
Keep it within 64 KiB. To omit artwork, remove the example files and the catalog's `icon` field.
