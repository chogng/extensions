---
name: plugin-starter
description: Creates or updates a Zeta Plugin package from a canonical bundled template, including `.zeta-plugin/plugin.json`, Skills, permissions, credential slots, README, and LICENSE. Use when the user asks to create, scaffold, package, or standardize a Zeta Plugin for a Marketplace submission.
---

# Create a Zeta Plugin

Create a package that is understandable to users before installation and acceptable to the canonical
Zeta Plugin validator. Use `assets/plugin-template/` as the starting point for a new package; preserve
an existing package's structure when updating it.

## Establish the package contract

1. Identify the publisher, Plugin name, SemVer version, user-facing purpose, and minimum compatible
   Zeta version.
2. List the capabilities the package actually provides. Add only contributions backed by real package
   paths.
3. List every required workspace, network, and process capability. Keep `permissions` empty when none
   are needed.
4. List credentials by slot name and contribution reference. Never place a secret value in the package.

Stop and request the missing decision when the publisher identity, executable behavior, network hosts,
or requested workspace access cannot be determined safely.

## Materialize the package

1. Copy `assets/plugin-template/` to the requested destination.
2. Replace every example identity in the directory layout, manifest, Skill frontmatter, and README.
3. Keep Plugin identity exact: `<publisher>/<plugin-name>` in the manifest and the matching Marketplace
   source path `plugins/<publisher>/<plugin-name>/<version>/`.
4. Use lowercase kebab-case for manifest-local contribution IDs. Make every package path relative to the
   Plugin root and slash-separated.
5. Remove unused example contributions and files. Do not add speculative permissions, credential slots,
   scripts, or documentation.

For a Skill contribution, make the manifest contribution ID, Skill directory name, and `SKILL.md`
frontmatter `name` identical. Put triggering context in the frontmatter description and keep the Skill
body focused on execution.

## Review security and discovery metadata

Write `displayName`, `description`, `license`, and `compatibility.zeta` for the person deciding whether to
install the package. Explain each non-empty permission in the Plugin README, including exact network
hosts and process side effects. Treat install, enable, grant, and invoke as separate lifecycle stages;
do not claim installation grants runtime authority.

## Validate

When working in the Marketplace registry, run its canonical validation commands from the repository
root. Fix manifest, path, Skill frontmatter, digest, and policy errors at their source. Never bypass the
validator or hand-edit generated distribution metadata.

Confirm before finishing:

- manifest ID and version match the Marketplace source path;
- every contribution and executable path exists inside the package;
- declared permissions are minimal and complete;
- README explains user value and non-empty authority requests;
- no secrets, symlinks, hard links, absolute paths, or parent traversal are present;
- the canonical validator accepts the package.
