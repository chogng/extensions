# Localization package template

Localization packages contain static locale catalogs. They are intentionally
product-independent: the Marketplace validates the package shape, while a
consumer validates its own bundle IDs and catalog version before applying it.

Keep one locale per package. The package root must contain:

```text
localization/package.json
```

The catalog uses `schemaVersion: 1`, a BCP-47-like `locale`, a producer-owned
`catalogVersion`, and a non-empty `bundles` object whose keys are opaque to the
Marketplace.
