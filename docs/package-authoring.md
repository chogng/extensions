# Package authoring contract

Marketplace packages are product-independent, versioned payloads paired with signed catalog
metadata. Start with the template for your package type.

| Template | Family directory | Purpose |
| --- | --- | --- |
| [Plugin](../templates/plugin/) | `plugins` | CLI commands, MCP servers, connectors or supported assets with optional Skills |
| [Skill](../templates/skill/) | `skills` | One independently installable workflow |
| [Language](../templates/language/) | `plugins` | Grammar, snippets, metadata, and optional LSP |
| [Editor](../templates/editor/) | `plugins` | Standard editor extension directory and optional executable runtimes |
| [Theme](../templates/theme/) | `plugins` | Static color theme assets |
| [Localization](../templates/localization/) | `plugins` | Static locale catalogs for a consuming product's UI |

Copy `package/` into `src/<family>/<name>/<version>/`. The root [Agent Plugins 1.0](https://agent-plugins.org/specification)
manifest is `plugin.json`. Use the canonical `$schema`, a registry name of up to 64 lowercase
letters, digits and single separating hyphens, a SemVer `version` and an English `description`.
Include `README.md` and the full `LICENSE`. The optional `license` string identifies the license.

Place registry fields under `extensions["io.github.chogng.extensions"]`. Choose an
[allowed publisher](../policy/allowed-publishers.txt). The publisher derives `<publisher>/<name>`.
Reserved namespaces bind `publisher` to `author.name`. Official Plugins require that name,
a release date in `updatedAt` (YYYY-MM-DD), and English and Simplified Chinese copy.
Archived releases keep their original source, metadata and download addresses.

## Package icons

The registry extension may declare `"icon": "assets/icon.svg"` relative to the payload root.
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
under `skills/<id>/assets/` by naming that exact path. The publisher never infers artwork from
Skill frontmatter. Changes to the artwork or declaration require a new package version.

## Family rules

Capability paths are package-relative and backed by real payload entries. Named MCP servers share the root `mcp.json`. Other capability paths must be unique. Paths must not
contain absolute paths, `..`, backslashes, symlinks, or hard links.

Every new package should explicitly declare its intended product windows in the signed catalog:
`"uiTargets": ["ide"]`, `["agents"]`, or `["ide", "agents"]`. The last form declares shared use.
The field is independent of package family, operating system, runtime and execution permissions;
authors must review the actual consumer workflows. Empty arrays, duplicate entries and unknown
values are rejected. Omission remains valid for immutable legacy versions and means “not declared”,
not shared support. Add metadata through a new version rather than editing a published manifest.
The generated web catalog, package details and product recommendation clients consume this same
signed declaration. See the [audited package classifications](ui-targets-audit.md).

### Skill

A `skill` release contains one `skills/<id>/SKILL.md` with any supporting files alongside it.
Each immediate child directory with a regular `SKILL.md` contributes a Skill named by that directory.
The consuming host interprets its frontmatter and instructions.

### Plugin

A `plugin` provides at least one connector, CLI command, MCP server or supported asset.
The Language, Editor, Theme and Localization templates all publish under `src/plugins/`.
Each asset contributes one fixed directory containing its own `package.json`. A plugin may
combine different asset roots and other capabilities. Standalone workflows use `skill`.
Declare CLI commands in the registry extension's `capabilities` array. For example:

```json
{"kind":"cli","id":"playwright-cli","path":"cli/playwright-cli.cjs","runtime":"node"}
```

Each command names a regular file under `cli/`. Use `node` for a host-provided Node.js
runtime or `direct` for a directly executable file. CLI and executable IDs must be
distinct. Include optional instructions under `skills/<id>/SKILL.md`. Installing the
package does not run the launcher or grant execution permission.

Add connectors to `capabilities`
in the registry extension. The publisher discovers bundled Skills and servers from the files below.
See the [Plugin template](../templates/plugin/package/plugin.json).

#### MCP servers

Use `"packageType": "plugin"` even for a single server. A plugin with only MCP servers
can omit `capabilities`. See the [example configuration](../templates/plugin/package/mcp.json).
The root `mcp.json` uses the Agent Plugins schema. The registry accepts credential-free HTTPS
and packaged stdio commands with fixed arguments. Custom headers, environment overrides, working-directory overrides and placeholder expansion are outside this publishing profile. Each key supplies a capability ID. Example for a Plugin

```json
{
  "$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
  "mcpServers": {
    "remote": { "type": "streamable-http", "url": "https://example.com/mcp" },
    "local": { "type": "stdio", "command": "./server/example", "args": [] }
  }
}
```

Commit the command with Git mode `100755`. On Windows, use
`git update-index --chmod=+x -- <path>` after staging the command.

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

A packaged stdio server may use a runtime lock in `plugin.json`. The registry extension's
`mcpRuntimes` object maps each stdio server ID to its lock. Example for the `local` server

```json
{
  "mcpRuntimes": {
    "local": {
      "type": "node",
      "version": ">=20",
      "dependencies": [
        {
          "name": "is-number",
          "version": "7.0.0",
          "artifacts": [
            {
              "target": "any",
              "sha256": "7b75c1057198cf97696909a9bee176c9c5e9bcb5b03bf3ecef2f484defadd51e"
            }
          ]
        }
      ]
    }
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

Leave `mcpRuntimes.<id>.dependencySource` unset or set it to `"registry"` for normal installations.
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

Language plugins declare at least one `languages[]` entry, and
expose `language/` as an `asset`. An LSP-enabled language references an executable
capability by ID; the capability declares whether consumers execute it directly or with Node.js:

```json
{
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
published packages; new packages use the explicit mapping.

For Language packages, catalog `languages[]` is authoritative for discovery and LSP launch. The
payload's `language/package.json` is authoritative for editor assets such as grammar, snippet, and
configuration paths. Validation requires both surfaces to declare the same language IDs
and file extensions, every referenced editor asset to be a real package file, and every grammar or
snippet language ID to be declared by the package.

### Editor

Editor plugins expose one
`asset` capability at `editor/` and may declare executable capabilities with explicit runtimes.
The directory contains the extension's public `editor/package.json` JSON object and its resources.
Start from `templates/editor/`.

This public extension manifest is the editor asset format. Its extension fields
and packaged runtime declarations remain opaque to the registry: validation, deterministic ZIP
creation, hashing, and signing preserve the original bytes. The consuming product owns API
compatibility, interpretation, permission grants, loading, and activation. This format does not
introduce a catalog consumer adapter; catalog `consumers` and `.marketplace/consumers/` remain
forbidden in new packages. Registry code must not interpret product-specific fields or
sidecars in the editor assets.

### Theme

Theme plugins expose `theme/` as an `asset`. The payload must
include `theme/package.json` and every declared theme JSON file.

### Localization

Localization plugins declare exactly one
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

The registry extension declares `packageType`, `publisher`, `source`, `displayName` and the
intended `uiTargets`. The `language` and `localization` asset roots require matching
`languages` and `localizations` declarations respectively. Declare connectors, assets and executables in `capabilities`.
Every executable declares its `runtime`. Skill or MCP declarations in that array are rejected.

The [manifest example](../templates/plugin/package/plugin.json) includes a localized listing.
The English summary is the root `description` string. Put additional summaries in `translations`.
Include the same languages plus `en` in `overview`, up to 32 languages. Localized summaries are
single lines of up to 120 characters. Each overview allows 4096 UTF-8 bytes. With only an English
summary, omit both maps and use up to 4096 UTF-8 bytes. The optional root `homepage` is a
credential-free HTTPS URL without a fragment. Set `showDownloadCount` to `false` to hide counts.
MCP imports record the exact official MCP Registry entry in `upstream`.

## Importing from the official MCP Registry

The importer creates a plugin under `src/plugins/<name>/<version>/` from one Registry record.

```bash
cargo run --locked -p marketplace-tool -- \
  import-mcp . marketplace io.github.microsoft/playwright-mcp latest
```

`latest` is resolved once and the generated plugin.json, Registry link, npm launcher, and package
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
