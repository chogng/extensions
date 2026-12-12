# Example Workflow

Copy the sibling `catalog.json` to `catalog/skills/<name>/<version>.json` and the contents of
`package/` to `src/skills/<name>/<version>/`.

Write the Marketplace summary in the catalog's `description`. For localized copy or a detailed
overview, supply `description` and `overview` as maps with matching language tags including `en`.
The consuming host interprets the instructions and frontmatter in `skill/SKILL.md` independently.
Keep supporting files such as `skill/assets/` inside the Skill's single capability.

Replace this README with usage instructions and prerequisites. Omit product-specific manifests
and consumer adapters.
