# Example Integration Plugin

This template represents a complete product integration such as GitHub or Linear. Its Connector is
the integration boundary; optional Skills provide workflows built on that integration.

Move `catalog.json` to `catalog/plugins/<name>/<version>.json` and copy the remaining payload to
`src/plugins/<name>/<version>/`. Replace the example Connector with real, documented integration
metadata. Products consume installed capabilities through their local Marketplace Manager;
do not add product-specific manifests or consumer adapters.

Replace the sample SVG and its notice in `assets/` with your artwork and attribution.
For brand icons, use an approved vector and preserve its paths and proportions.
Keep `icon.svg` transparent with a square `viewBox`. Use simple paths,
groups, circles or rectangles with literal hex colors and no scripts, styles or references.
Keep it within 64 KiB. To omit artwork, remove the example files and the catalog's `icon` field.
