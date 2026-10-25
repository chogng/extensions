---
name: plugin-starter
description: Creates or updates a product integration Plugin from the bundled template, including catalog metadata, capabilities, optional consumer adapters, README, and LICENSE. Use when the user asks to scaffold or standardize a Marketplace Plugin.
---

# Create a Marketplace Plugin

Create a Plugin that is understandable before installation and valid without requiring any
particular product. Use `assets/plugin-template/` as the starting point for a new package; preserve
an existing package's structure when updating it.

## Establish the package contract

1. Identify the publisher, package name, SemVer version, user-facing purpose, and license.
2. List only operational Plugin capabilities backed by real payload paths: Skills, MCP servers,
   connectors, or executables. Supporting files inside a capability are not separate capabilities.
3. Decide whether any consumer requires extra metadata. Keep `consumers` absent when none does.
4. Never place secret values in the package or catalog manifest.

Stop and request the missing decision when publisher identity, executable behavior, network access,
or consumer-specific semantics cannot be determined safely.

## Materialize the package

1. Copy `assets/plugin-template/` to the requested Plugin destination.
2. Replace example identities in the source path, `catalog.json`, Skill frontmatter, and README.
3. Keep the manifest identity exact: `<publisher>/<package>` and matching source package name
   `src/plugins/<package>/<version>/`, with catalog at `catalog/plugins/<package>/<version>.json`.
4. Keep `packageType` set to `plugin`; standalone Skills, MCPs, Languages, and Themes use their own
   package families and templates.
5. Use lowercase kebab-case capability IDs and canonical package-relative paths.
6. Remove unused examples. Do not add speculative capabilities or consumer adapters.

For a Skill, make the capability ID, directory name, and `SKILL.md` frontmatter `name` identical.
Put triggering context in the frontmatter description and execution guidance in the body.

## Validate

Run the Marketplace repository's canonical validator. Fix catalog, path, Skill frontmatter, digest,
and policy errors at their source. Never hand-edit generated TUF metadata.

Confirm before finishing:

- catalog identity and version match the source path;
- every capability path exists inside the payload;
- consumer metadata is optional, explicit, and stored at its declared path;
- README explains user value;
- no secrets, symlinks, hard links, absolute paths, or parent traversal are present;
- the product-independent validator accepts the package.
