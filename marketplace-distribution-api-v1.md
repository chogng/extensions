# Marketplace distribution API v1

> Status: current remote consumer contract. Marketplace publishes a static signed distribution;
> each product owns its local Marketplace Manager.

## Boundary

Marketplace exposes only remote discovery and verified package acquisition:

```mermaid
flowchart LR
    Product["Product UI / App Server"] --> Manager["Product-local Marketplace Manager"]
    Manager --> Client["Product remote client"]
    Client -->|"HTTPS"| Pages["Marketplace static distribution"]
    Pages --> Metadata["TUF metadata + catalog"]
    Pages --> Targets["revocations + package targets"]
    Manager --> Store["Product-local artifact and installation store"]
    Manager --> Runtime["Product capability runtimes"]
```

| Responsibility | Remote Marketplace | Product-local Manager |
| --- | --- | --- |
| package authoring policy and catalog | ✅ | ❌ |
| publisher delegation, signing, revocation | ✅ | ❌ |
| HTTPS/TUF metadata and exact package bytes | ✅ | consume and verify |
| local cache, artifact materialization and install state | ❌ | ✅ |
| update, uninstall, leases and opaque resources | ❌ | ✅ |
| permission, authentication and activation | ❌ | product runtimes |

The remote repository does not run a Manager process and does not expose `install`, `uninstall`,
`acquireCapability`, or filesystem APIs. Those operations are local product behavior.

## Plugin assets

New releases use `packageType` values `plugin` and `skill`. For schema 2 plugins, map each
signed `asset` capability by its exact `path`. The roots `language`, `theme`, `editor` and
`localization` identify the resource type. Each root contains a `package.json` and may
appear once per plugin. Filter by capability to discover these resources. Capability IDs
are publisher-defined. Language and localization metadata stay in the signed manifest.
Assets grant no execution permissions. Consumers must support these mappings before
switching to the new distribution.

## CLI capabilities

A plugin may declare a `cli` capability in its packaged manifest. For strict v1
readers the signed `marketplaceCatalog.manifest.capabilities` array carries it as
an `executable`. The same TUF target has a signed `marketplaceCli` array of those
capability IDs. Each ID must refer to one distinct executable under `cli/` in
a schema v2 plugin with runtime `node` or `direct`. Clients must not infer CLI
commands from ordinary executables. Installation never grants process permission.

## Static endpoints

A deployment publishes two HTTPS base URLs and one trust anchor delivered out of band:

```text
metadataBaseUrl  https://<host>/<distribution>/metadata/
targetsBaseUrl   https://<host>/<distribution>/targets/
trustedRoot      TUF root.json pinned by the consuming product
```

The TUF repository signs catalog metadata, revocations and immutable package ZIP targets. Consumers
must use consistent snapshots, enforce expiry and rollback protection, verify the exact target before
extraction, and reject revoked `(id, version, digest)` identities.

The signed catalog is the search/get API. Exact package targets are the download API. GitHub Pages,
another static host or a CDN may serve these bytes without changing the contract.

The optional signed manifest field `uiTargets` contains `ide`, `agents`, or both. It declares
intended product windows, independently of capability kind and runtime. Absence denotes an
unclassified legacy package. Clients must preserve that absence rather than infer shared support.
New declarations are published under a new immutable package version; old targets and manifests
remain available with their original bytes.

## Language discovery

The publisher builds the signed `marketplace/languages/index.json` (schema version 2)
from `languages[]` in listed, unrevoked plugins with a `language/` asset. Each language
entry groups aliases, file extensions and package references by language ID. Several
language IDs can reference the same package without duplicating its payload.

For LSP support, a package reference sets `lsp` to true. In schema 2 packages,
`languageServer` identifies the executable capability in the signed manifest.
Consumers use that capability's package-relative path and `direct` or `node` runtime.

## MCP servers

New releases expose MCP servers as `mcp` capabilities of a `plugin`. Each server ID selects an
entry in the same root `mcp.json`. For imports, the verified ZIP contains the Registry reference
in `plugin.json`. The v1 catalog manifest reserves `upstream` for legacy standalone MCP releases.
The retired browser MCP releases are revoked. Install `marketplace/playwright-browser` or `marketplace/chrome-devtools`.

## Package licenses

Every package ZIP includes `LICENSE` at its root. New releases omit
`marketplaceCatalog.manifest.license`. Previously published releases retain the field in
signed metadata. Clients must accept both forms and consult the verified package's
`LICENSE` for the license text.

## Package descriptions

`marketplaceCatalog.manifest.description` remains an English string in the signed v1 target.
When the corresponding source manifest provides localized copy, the same target also carries
`marketplaceListing.description` and `marketplaceListing.overview` as language-to-text maps.
Select the requested language or fall back to `en`. Treat both fields as plain text. If the
listing is absent, use the manifest description alone. Copy belongs to the exact release.
Website options `homepage` and `showDownloadCount` stay out of the v1 wire manifest.

## MCP previews

The signed ZIP target may include `marketplaceMcpPreviews`, keyed by declared MCP
capability ID. The publisher emits one entry per server. The strict
`marketplaceCatalog.manifest` stays unchanged.

| Field | Signed value |
| --- | --- |
| `hosting` | `local` for stdio or `<server-id>_hosted` for a remote service |
| `api_url` | Optional public HTTPS base URL of the upstream API, omitted when the author leaves it unset or supplies `null` |
| `mcp_url` | Public HTTPS MCP endpoint, or `null` for local servers and endpoints with credentials, query parameters, fragments or no displayable address |
| `tools` | Raw public tool names in declaration order, or `[]` when unspecified |
| `label`, `description` | Optional localized text from the [release](templates/plugin/README.md#工具预览与连接器) |
| `connectors` | Optional map of connector IDs to display names derived from each connector's `mcpServer` binding |

A server running locally can call an external API. The API address is display data
and grants no permissions. Only the transport between the
client and the MCP server determines `hosting` and `mcp_url`. For example

```json
{
  "marketplaceMcpPreviews": {
    "search": { "hosting": "local", "api_url": "https://api.example.org", "mcp_url": null, "tools": ["search_papers"] },
    "library": { "hosting": "library_hosted", "mcp_url": "https://example.org/mcp", "tools": [] }
  }
}
```

Consumers match the source, package, version and digest before showing the preview.
Ignore missing or invalid preview data. Show each unbound server separately. A binding
groups the preview under its connector and grants no account or tool authority. Only
the installed runtime supplies connection actions and the current tool list.

## Developer and discovery metadata

The signed target may include `marketplaceListing.developer` (plain name) and
`marketplaceListing.updatedAt` (YYYY-MM-DD). The date is independent of the client's time zone.
A client can verify the developer by matching the trusted source, delegated publisher and
signed developer name against its policy. The `source` field describes content provenance. A display name alone grants no privileges.

A signed target with `marketplaceUnlisted: true` remains available by package ID and version.
Omit the package from search and browsing. The publisher applies this flag to all releases
of an ID in [the unlisted policy](policy/unlisted-packages.txt). It leaves the archived
bytes and release identity unchanged. Revocations still take precedence.

## Package artwork

The optional schema 2 manifest field `icon` names an SVG inside the immutable ZIP. For each
declaration the publisher also signs `packages/<manifest-id>/<version>/icon.svg` under the
same publisher delegation. The detached target contains exactly the archived image bytes.
It carries no package identity metadata and is never a separate catalog result.

Resolve an exact non-revoked release first. Read the detached target through TUF on demand
or reuse a local copy after checking its signed length and SHA-256. Use a default glyph
for missing or invalid artwork. Never resolve the manifest path against a web origin.
Consumers with strict manifest decoders must accept the optional field before rollout.

## Consumer obligations

A product remote client:

1. loads only an out-of-band trusted root selected by the product distribution;
2. refreshes TUF metadata and fails closed when trust, expiry, rollback or target verification fails;
3. validates catalog identity, publisher policy, capability paths and normalized package digest;
4. extracts only into private staging owned by its local Manager;
5. never exposes target URLs, archive paths, cache paths or extracted paths through product DTOs.

The local Manager converts signed package declarations into its own stable `PackageRef`,
`CapabilityRef`, installation and lease contracts. Those local contracts belong to the consuming
product and are intentionally not specified or implemented in this repository.

## Non-goals

- no Marketplace Manager binary or JSONL compatibility service;
- no product installation database or local artifact store;
- no consumer-specific deployment adapter;
- no activation, credential or permission authority;
- no requirement that consumers use Rust or share implementation crates with this repository.
