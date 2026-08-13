# Example Integration Plugin

This payload is a product integration Plugin. Replace the example identity, Connector, and content
before submission. Keep `catalog.json` aligned with `src/plugins/<package>/<version>/` and
`catalog/plugins/<package>/<version>.json`, and ensure every capability path exists.

The Connector defines the integration boundary. Files inside a bundled Skill, including its
`assets/` directory, belong to that Skill and do not need their own catalog capability.

Add `.marketplace/consumers/<host>.json` and a matching catalog `metadataPath` only when a particular
consumer requires extra semantics. Do not include secrets or speculative capabilities.
