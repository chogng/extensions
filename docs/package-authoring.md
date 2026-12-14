# Package authoring contract

Marketplace packages are product-independent, versioned payloads paired with signed catalog
metadata. Start with the template for your package type.

| Template | Family directory | Purpose |
| --- | --- | --- |
| [Plugin](../templates/plugin/) | `plugins` | Complete product integration such as GitHub or Linear |
| [Skill](../templates/skill/) | `skills` | One independently installable workflow |
| [MCP](../templates/mcp/) | `mcp` | One local or remote MCP integration |
| [Language](../templates/language/) | `languages` | Grammar, snippets, metadata, and optional LSP |
| [Editor](../templates/editor/) | `editors` | Standard editor extension directory and optional executable runtimes |
| [Theme](../templates/theme/) | `themes` | Static color theme assets |
| [Localization](../templates/localization/) | `localizations` | Static locale catalogs for a consuming product's UI |

Copy the contents of `package/` to `src/<family>/<name>/<version>/` and `catalog.json` to
`catalog/<family>/<name>/<version>.json`. Replace the template's `example` publisher with an
[allowed namespace](../policy/allowed-publishers.txt). The manifest ID is `<publisher>/<name>`.
Keep both the publisher and the `source` value out of the directory hierarchy.
A policy entry of the form `namespace=developer` binds the namespace and the named package
developer to each other. Keep the original provenance in `source` for redistributed Skills. New official plugins require
a plain `developer` name of 1–128 UTF-8 bytes and a calendar date in `updatedAt` (YYYY-MM-DD).
Both fields belong to the localized listing. Use the date of this release. Consumers determine
developer verification from their own trust policies.

Include `README.md` and `LICENSE` at the package root. Replace the template license with the
terms for your package. Omit `license` from new catalogs, including when copying an older
manifest. Leave the original published version intact.

## Package icons

Any schema 2 catalog may declare `"icon": "assets/icon.svg"` relative to the payload root.
Use a transparent background with a square `viewBox`. Review the icon at **32 × 32 CSS pixels**
next to other catalog entries on both light and dark backgrounds. Aim for a visible long edge
of about 30 px. Round or open shapes can use the full 32 px. Center the visible artwork by eye
and keep gaps and strokes distinct at actual size. Adjust the `viewBox` to remove excess padding
without clipping the artwork.

For brand marks, start with an approved SVG and preserve its paths and proportions.
Replace the sample attribution in `assets/NOTICE.txt` with the source and applicable notices.
The static UTF-8 SVG profile allows up to 64 KiB, one SVG root, groups, paths, circles
and rectangles. Use literal hex colors or `none`, numeric geometry, stroke width, line caps,
line joins, fill rule and opacity. Flatten transforms. Omit styles, scripts, event handlers,
references, animation, comments, DTDs and XML declarations. Include any required attribution.
Remove the sample files and icon declaration if unused.

The image is package metadata and needs no capability. A standalone Skill may reuse an SVG
under `skill/assets/` by naming that exact path. The publisher never infers artwork from
Skill frontmatter. Changes to the artwork or declaration require a new package version.

## Family rules

Capability paths are package-relative, unique, and backed by real payload entries. Paths must not
contain absolute paths, `..`, backslashes, symlinks, or hard links.

Every new package should explicitly declare its intended product windows in the signed catalog:
`"uiTargets": ["ide"]`, `["agents"]`, or `["ide", "agents"]`. The last form declares shared use.
The field is independent of package family, operating system, runtime and execution permissions;
authors must review the actual consumer workflows. Empty arrays, duplicate entries and unknown
values are rejected. Omission remains valid for immutable legacy versions and means “not declared”,
not shared support. Add metadata through a new version rather than editing a published manifest.
The generated web catalog, package details and product recommendation clients consume this same
signed declaration. See the [audited package classifications](ui-targets-audit.md).

### Plugin

Plugin catalogs use `"packageType": "plugin"`. A Plugin must declare a `connector` or `mcp`
capability and may bundle Skills. For guided scaffolding use
[Plugin Starter](../src/skills/plugin-starter/1.1.2/skill/SKILL.md). The bundled template
is a snapshot of `templates/plugin/`. When updating the starter, copy the current template
into `skill/assets/plugin-template/` in the new Skill version and keep published snapshots intact.

### Skill

Skill catalogs use `"packageType": "skill"` and declare exactly one `skill` capability at `skill/`:

```text
skill/SKILL.md
```

Marketplace verifies that the declared directory and `SKILL.md` exist, but does not parse or
constrain Skill frontmatter. The host interprets instructions and trigger descriptions.
The Marketplace displays the [catalog fields](#catalog-fields) independently.
Authors should follow the target host's conventions without turning them into registry integrity
requirements.

### MCP

MCP catalogs use `"packageType": "mcp"` and declare exactly one `mcp` capability at
`mcp/package.json`. The definition may use an HTTP endpoint:

```json
{"schemaVersion": 1, "transport": "http", "url": "https://example.com/mcp"}
```

Or a packaged stdio executable:

```json
{"schemaVersion": 1, "transport": "stdio", "command": "server/example", "args": []}
```

Commit the command with Git mode `100755`. On Windows, use
`git update-index --chmod=+x -- <path>` after staging the command.
If the Linux publisher rejected an unpublished submission because its declared stdio command
was stored as `100644`, history checks accept a correction to `100755` for that command alone.
Its Git blob, the catalog, and every other file in the release must remain unchanged.

When an authoritative upstream MCP is already available from a public runtime registry, the
packaged command may be a thin launcher that obtains an exact pinned upstream version. Do not use a
moving tag such as `latest`. Document the required runtime, package manager, first-run network
access, and cache behavior in the package README. Vendor the complete upstream dependency tree only
when the package explicitly promises offline or fully self-contained execution.

#### Naming MCP tools for Ash

Name tools by application and action. Word is the application domain. DOCX describes a
file format. Excel and PowerPoint follow the same rule. Use snake_case for actions and
let Ash build `mcp_{publisher}_{application}_{action}`. Select the actual name advertised
by the host, including its digest when aliases collide or exceed 64 ASCII characters.

| Package | MCP capability | Remote tool | Usual model name |
| --- | --- | --- | --- |
| `ash/docs` | `word` | `read_document` | `mcp_ash_word_read_document` |
| `ash/docs` | `word-files` | `read_file` | `mcp_ash_word_read_file` |
| `ash/sheets` | `excel-files` | `create_workbook` | `mcp_ash_excel_create_workbook` |
| `ash/slides` | `powerpoint` | `add_slide` | `mcp_ash_powerpoint_add_slide` |

Use a separate `<application>-files` server when file processing requires its own runtime.
Set `_meta["ash/toolNamespace"]` to the application on its file tools. The alias has no effect
on routing or authorization. Keep upstream names intact for third-party tools.

The `document-provider` connector names its local application server in `mcpServer`.
Only the app calls `document_provider` to describe, connect, bind and disconnect. Give each
live operation its own model-visible tool with typed fields. Require the confirmed handle
from `params._meta["ash/document"]`, check the revision before writing and invalidate
snapshots after edits. Keep handles out of tool arguments and results. Test discovery and
calls using the original remote names. Publish contract changes in a new version.

#### Managed Python and Node.js servers

A packaged stdio definition can include a `runtime` lock. Declare one per server so different
servers in a Plugin can use different environments. Keep the command executable and relative
to the signed package. See the [Docs Python lock](../src/plugins/docs/0.7.0/mcp/word-files.json)
and [Word provider](../src/plugins/docs/0.7.0/mcp/word.json).

```json
{
  "schemaVersion": 1,
  "transport": "stdio",
  "command": "server/example.mjs",
  "args": [],
  "runtime": {
    "type": "node",
    "version": ">=20",
    "dependencies": [{
      "name": "is-number",
      "version": "7.0.0",
      "artifacts": [{
        "target": "any",
        "sha256": "7b75c1057198cf97696909a9bee176c9c5e9bcb5b03bf3ecef2f484defadd51e"
      }]
    }]
  }
}
```

- Use `python` for a `.py` entry and `node` for `.cjs`, `.mjs` or `.js`. Specify a nonempty
  semver version requirement for the host interpreter. Keep the whole MCP definition within 64 KiB.
- Lock every direct and transitive library in one flat list of up to 128 distinct names.
  Pin three-part release versions and lowercase SHA-256 hashes of the original archives.
  An empty list means the server uses only the interpreter and packaged code.
- Python names use normalized lowercase hyphenated spelling. Each artifact gives the `wheel`
  path relative to `https://files.pythonhosted.org/packages/`. Use `any` for a pure
  Python 3 wheel (including `py2.py3-none-any`) or provide a CPython wheel per supported target and constrain the ABI
  minor version. Supported triples pair `x86_64` or `aarch64` with `pc-windows-msvc`,
  `apple-darwin`, `unknown-linux-gnu` or `unknown-linux-musl`.
- Node packages use one `any` tarball per package from the canonical npm registry.
  Select libraries that work with a flat node_modules tree and require no installation scripts.
  Keep node_modules outside the payload. Source builds, package scripts, editable dependencies,
  Python wheel data relocation and .pth files are unsupported.
- Document runtime and network requirements. Hosts can prepare isolated environments during
  installation, reusing verified archives across packages. The publisher validates the declaration
  without fetching dependencies or running code. Use a new package version for lock changes.

#### Offline dependency archives

Leave `runtime.dependencySource` unset or set it to `"registry"` for normal installations.
For an offline release set it to `"bundled"` on every managed stdio server. Keep the same
version pins, targets, hashes and wheel paths. Place the original archives at the package root
under `mcp-dependencies/<lowercase-sha256>.whl` for Python or
`mcp-dependencies/<lowercase-sha256>.tgz` for Node.js. One file can serve several entries.
The publisher checks every declared target. The host reads only the selected target from
the signed package, verifies its digest and rejects missing or damaged files without trying
the network or cache. The usual 16 MiB file and 256 MiB package limits apply.

The [staging helper](../tools/bundle_mcp_dependencies.py) takes a validated release selector
and a new output directory. Use Python 3.11+ in the repository root. On a connected build
machine, run the first command to download pinned files. The second command demonstrates
rebuilding from an existing archive directory with no downloads.

```sh
python tools/bundle_mcp_dependencies.py plugins/docs/0.7.0 dist/offline/docs --download
python tools/bundle_mcp_dependencies.py plugins/docs/0.7.0 dist/rebuilt/docs --archives dist/offline/docs/mcp-dependencies
```

The output is an unsigned staging directory. Review redistribution licenses, notices and
runtime requirements, then use the normal validation and signing process for a new release.
Never modify a published payload or reuse its version. Offline dependency delivery still
requires a host-provided interpreter and a trusted channel for the signed plugin itself.

### Language

Language catalogs use `"packageType": "language"`, declare at least one `languages[]` entry, and
expose `language/` as an `asset`. An LSP-enabled schema 2 language references an executable
capability by ID; the capability declares whether consumers execute it directly or with Node.js:

```json
{
  "schemaVersion": 2,
  "languages": [
    {
      "id": "example",
      "displayName": "Example",
      "languageServer": "example-language-server"
    }
  ],
  "capabilities": [
    {
      "kind": "executable",
      "id": "example-language-server",
      "path": "server/example-language-server",
      "runtime": "node"
    }
  ]
}
```

`runtime: "node"` means the consumer invokes `node <capability path>` with a supplied Node.js
runtime. `runtime: "direct"` means it executes the package path itself. Language server entrypoints
use LSP over stdio with no required arguments. Schema 1 `lsp` flags remain valid only for existing
published packages; new packages use the explicit schema 2 mapping.

For Language packages, catalog `languages[]` is authoritative for discovery and LSP launch. The
payload's `language/package.json` is authoritative for editor assets such as grammar, snippet, and
configuration paths. Schema 2 validation requires both surfaces to declare the same language IDs
and file extensions, every referenced editor asset to be a real package file, and every grammar or
snippet language ID to be declared by the package.

### Editor

Editor catalogs use `"packageType": "editor"` with `schemaVersion: 2`. They expose exactly one
`asset` capability at `editor/` and may declare executable capabilities with explicit runtimes.
The directory contains the extension's public `editor/package.json` JSON object and its resources.
Start from `templates/editor/`.

This public extension manifest is the Editor family's native asset format. Its extension fields
and packaged runtime declarations remain opaque to the registry: validation, deterministic ZIP
creation, hashing, and signing preserve the original bytes. The consuming product owns API
compatibility, interpretation, permission grants, loading, and activation. This format does not
introduce a catalog consumer adapter; catalog `consumers` and `.marketplace/consumers/` remain
forbidden in new schema 2 packages. Registry code must not interpret product-specific fields or
sidecars in the editor assets.

### Theme

Theme catalogs use `"packageType": "theme"` and expose `theme/` as an `asset`. The payload must
include `theme/package.json` and every declared theme JSON file.

### Localization

Localization catalogs use `"packageType": "localization"` and declare exactly one
`localizations[]` entry. They expose `localization/` as an `asset`; the payload must contain
`localization/package.json` with `schemaVersion: 1`, the declared `locale`, language names, a
`catalogVersion`, and a non-empty `bundles` object:

```json
{
  "schemaVersion": 1,
  "locale": "fr",
  "languageName": "French",
  "localizedLanguageName": "Français",
  "catalogVersion": "consumer-1",
  "bundles": {
    "opaque.bundle.id": {
      "message.key": "Translated message"
    }
  }
}
```

Bundle IDs and message keys are opaque to the Marketplace. A consumer must validate that the
catalog targets its own product and catalog version before applying it; the registry never embeds
product-specific install or activation logic.

## Catalog fields

Every catalog declares `schemaVersion`, `packageType`, `source`, `id`, `version`, `displayName`,
`description`, and at least one capability. Only Language packages declare `languages[]`.
Only Localization packages declare `localizations[]`.
New schema 2 catalogs must not declare consumer-specific metadata. Product-local Marketplace
Managers normalize the signed capability declarations instead of depending on package-native adapters.

Each version's catalog is the only source for its Marketplace copy and display options.
For an English summary alone, supply a nonblank `description` string of up to 4096 UTF-8 bytes
and omit `overview`. For an overview or translations, use
the schema 2 [manifest example](../templates/plugin/catalog.json). Supply `description` and
`overview` as maps with matching language tags, including `en`, up to 32 languages. For each
language write a single-line summary of up to 120 characters and a distinct plain-text overview
of up to 4096 UTF-8 bytes. Keep full instructions in the package README. The release history
check requires both `en` and `zh-CN` for new official plugin releases.

Schema 2 accepts an optional `homepage` HTTPS URL without credentials or a fragment.
The site shows download counts by default. Set `showDownloadCount` to `false` to hide them.
Like other catalog fields, changes to copy and display settings require a new version.

Schema 1 `consumers` and `.marketplace/consumers/<consumer>.json` remain readable only to preserve
verification of already-published immutable packages. They are legacy transition representation,
not a public Manager API or a valid starting point for new packages.

Author new catalogs with `schemaVersion: 2`. The validator still accepts schema 1 so published
records remain verifiable. In schema 2, every `executable` capability declares its `runtime`, and
`runtime` is invalid on other capability kinds.

Schema 2 MCP catalogs may include a signed `upstream` reference to the exact official MCP Registry
record used during import. This is discovery provenance, not an endorsement and not the package's
publisher identity. `source` continues to describe Marketplace provenance independently.

## Importing from the official MCP Registry

Use the importer to turn one upstream Registry record into a reviewable Marketplace submission:

```bash
cargo run --locked -p marketplace-tool -- \
  import-mcp . marketplace io.github.microsoft/playwright-mcp latest
```

`latest` is resolved once and the generated catalog, Registry link, npm launcher, and package
version all use the returned exact SemVer. Existing identities are never overwritten. The importer
requires `curl` and currently accepts only:

- credential-free HTTPS Streamable HTTP endpoints; or
- exact-version npm stdio packages with no required environment variables or package arguments.

The generated files are a draft, not an automatic publication. Review the upstream identity,
license, runtime and network requirements, permissions, README, and default arguments before
validation and signing. Entries needing credentials or required configuration stay out of the
one-click path until the product has a corresponding setup flow.

## Publishing behavior

The publisher validates and signs package bytes but does not install packages or execute MCP or LSP
servers. A consuming product's local Marketplace Manager owns download materialization, persistence,
update, uninstall, and capability acquisition. It never grants product permissions, obtains credentials,
or activates capabilities. The remote boundary is canonical in
[`marketplace-distribution-api-v1.md`](marketplace-distribution-api-v1.md).

Language discovery is generated from signed `language` catalog records at
`marketplace/languages/index.json`.

Run the workspace checks from the repository root.

```bash
cargo fmt --all -- --check
cargo test --locked --workspace
cargo clippy --locked --workspace --all-targets -- -D warnings
cargo run --locked -p marketplace-tool -- validate .
```

For a pull request, [check the committed changes](publishing.md#published-version-identity)
against the target branch. This also checks the bilingual copy required for official plugins.
