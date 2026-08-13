# Commit

`marketplace/commit` inspects staged or working-tree changes and drafts one high-quality
Conventional Commit message by default. It includes guidance for type and scope selection, breaking
changes, multi-area commit bodies, and pre-PR conflict avoidance.

The bundled `scripts/suggest_commit.sh` helper provides a deterministic first draft from changed
file paths. The Skill reads git state but only creates a commit when the user asks it to do so.

## Package identity

- Package: `marketplace/commit`
- Version: `1.0.0`
- Skill: `commit`
- License: MIT
