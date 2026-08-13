# Example Skill

Copy the sibling `catalog.json` to `catalog/skills/<name>/<version>.json` and this `package/`
directory to `src/skills/<name>/<version>/`. The `skill/` directory contains the independently
installable Skill.

Only when the package targets a specific consumer, add
`.marketplace/consumers/<host>.json` and point the sibling catalog's
`consumers.<host>.metadataPath` at it. The Marketplace can validate and publish the package without
any consumer.

Supporting files inside `skill/`, including its `assets/` directory, are part of the Skill and are
not separate catalog capabilities.
