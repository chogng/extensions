# Example Integration Plugin

This template represents a complete product integration such as GitHub or Linear. Its Connector is
the integration boundary; optional Skills provide workflows built on that integration.

Copy the sibling catalog to `catalog/plugins/<name>/<version>.json` and this payload to
`src/plugins/<name>/<version>/`. Replace the example Connector with real, documented integration
metadata. Products consume installed capabilities through their local Marketplace Manager;
do not add product-specific manifests or consumer adapters.
