# Example Skill

Copy the sibling `catalog.json` to `catalog/skills/<name>/<version>.json` and this `package/`
directory to `src/skills/<name>/<version>/`. The `skill/` directory contains the independently
installable Skill.

Products consume the installed Skill through their local Marketplace Manager. Do not add
product-specific manifests, package paths, or consumer adapters to a new package.

Supporting files inside `skill/`, including its `assets/` directory, are part of the Skill and are
not separate catalog capabilities.
