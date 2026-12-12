# Signed publishing pipeline

## Ownership

| Surface | Source of truth | Published result |
| --- | --- | --- |
| Plugin discovery | `catalog/plugins/<name>/<version>.json` | signed `marketplaceCatalog` custom metadata |
| Skill discovery | `catalog/skills/<name>/<version>.json` | signed `marketplaceCatalog` custom metadata |
| MCP discovery | `catalog/mcp/<name>/<version>.json` | signed `marketplaceCatalog` custom metadata |
| Language discovery | `catalog/languages/<name>/<version>.json` | signed `marketplaceCatalog` custom metadata |
| Editor discovery | `catalog/editors/<name>/<version>.json` | signed `marketplaceCatalog` custom metadata |
| Localization discovery | `catalog/localizations/<name>/<version>.json` | signed `marketplaceCatalog` custom metadata |
| Theme discovery | `catalog/themes/<name>/<version>.json` | signed `marketplaceCatalog` custom metadata |
| Language index | `language` `languages[]` declarations | signed `targets/marketplace/languages/index.json` |
| Plugin payload | `src/plugins/<name>/<version>/` | `targets/packages/.../<version>.zip` |
| Skill payload | `src/skills/<name>/<version>/` | `targets/packages/.../<version>.zip` |
| MCP payload | `src/mcp/<name>/<version>/` | `targets/packages/.../<version>.zip` |
| Language payload | `src/languages/<name>/<version>/` | `targets/packages/.../<version>.zip` |
| Editor payload | `src/editors/<name>/<version>/` | `targets/packages/.../<version>.zip` |
| Localization payload | `src/localizations/<name>/<version>/` | `targets/packages/.../<version>.zip` |
| Theme payload | `src/themes/<name>/<version>/` | `targets/packages/.../<version>.zip` |
| Revocations | `revocations/revocations.json` | `targets/marketplace/revocations.json` |
| Publisher policy | `policy/allowed-publishers.txt` | `publishers/<publisher>` delegations |
| Trust anchor | `distribution/trusted-root.json` | versioned TUF root metadata |
| Online keys | GitHub secrets | targets, delegated targets, snapshot, timestamp signatures |

Marketplace validation and publication require no consumer source tree, dependency, release status or pinned root.

## Local release rehearsal

Keep test or production keys outside the repository:

```bash
cargo run --locked -p marketplace-tool -- init-keys \
  /absolute/path/to/keys /absolute/path/to/trusted-root.json
cargo run --locked -p marketplace-tool -- build \
  . /absolute/path/to/keys /absolute/path/to/trusted-root.json dist 1
cargo run --locked -p marketplace-tool -- verify \
  . dist /absolute/path/to/trusted-root.json
```

网页资源在 Rust 构建前由 TypeScript 编译：

```bash
npm ci
npm run build:web
```

`build` validates source, writes deterministic ZIPs, calculates `marketplace-package-v1` digests,
creates every configured publisher delegation, signs generic `marketplacePackage` and
`marketplaceCatalog` metadata, writes the aggregated signed language index, writes the exact revocation target,
and generates the static web catalog. `site/index.html` and `site/catalog.css` are static presentation assets;
the generated `catalog-data.json` contains normalized manifest data, and `site/catalog.ts` compiles to the shared
`site/catalog.js` card component. Adding a validated package therefore only changes package source and its
manifest; the publisher fills the data file automatically. `verify::verify_distribution` checks the generated
data, component, stylesheet, and static pages against the repository sources.
It then loads the result through `tough`, checks signatures, roles, target paths, custom metadata, target bytes,
revocations and one-to-one source identity without invoking a product client.

## Local web preview

To inspect the exact static Pages output before publishing, run this from the repository root:

```bash
./tools/preview-pages.sh
```

The script runs `validate`, creates ephemeral TUF keys, runs the same `build` and `verify` commands used by
the release workflow, and serves the verified `dist` directory at `http://127.0.0.1:4173/`. Use
`MARKETPLACE_PREVIEW_PORT=4174 ./tools/preview-pages.sh` to select another port. The temporary keys and
distribution are removed when the server stops; no production key, GitHub Release, or GitHub Pages write is
involved.

## Published version identity

```bash
cargo run --locked -p marketplace-tool -- check-history . <base-revision>
```

The gate rejects replacement of any payload version root or catalog version manifest already present in the base,
removal of revocation tombstones, reuse of a revoked identity with different bytes, and ordinary trusted-root
edits. A published package may be removed only after its exact revocation tombstone has been added. A reviewed
root rotation may explicitly add `--allow-trust-root-rotation`; this flag does not make an invalid TUF rotation
valid.

## CI release

`.github/workflows/publish.yml` publishes static TUF metadata and targets from `main` when manually dispatched,
and refreshes metadata weekly before expiration. Ordinary pushes run validation without publishing. Metadata
versions use repository-wide `GITHUB_RUN_ID`; timestamp expires after 14 days, snapshot after 30 days, and
targets/delegations after 90 days.

The same controlled run mirrors each package ZIP to a version-specific GitHub Release asset. Existing assets are
accepted only when their GitHub digest matches the freshly built ZIP; different bytes under the same package
identity fail publication. Repository administrators may remove an asset or release, but publication never
overwrites one. The generated catalog reads public Release download counts in the browser and falls back to the
Pages ZIP when the GitHub API is unavailable.

The validated version manifest supplies the website and signed catalog. The publisher derives the
English summary and optional signed `marketplaceListing` from that exact version. The website
uses the latest non-revoked manifest for each package, including its optional `homepage` link
and `showDownloadCount` flag (default `true`). To reset one
GitHub counter, manually run `Publish Extensions` with the `reset_download_count` input set to an exact reference
such as `marketplace/github@0.1.0`. The write-authorized workflow deletes and reuploads the same verified asset;
it cannot set an arbitrary count or replace the package with different bytes.

The workflow expects these neutral secrets:

- `TUF_TARGETS_KEY_PK8_BASE64`
- `TUF_SNAPSHOT_KEY_PK8_BASE64`
- `TUF_TIMESTAMP_KEY_PK8_BASE64`
- `TUF_PUBLISHER_KEY_PK8_BASE64`

The root private key remains offline. The current deployment uses one online publisher key for namespaces listed
in policy; opening third-party self-service publishing should replace that with independent publisher key custody,
not share this key.

During the publisher-neutral naming migration, CI falls back to the legacy
`TUF_PUBLISHER_CHOGNG_KEY_PK8_BASE64` secret when `TUF_PUBLISHER_KEY_PK8_BASE64` is not configured.

Repository-owner engine development may update `main` directly after local validation. External package
submissions and trust-sensitive changes should still receive independent review. CI validates both pushes and PRs;
publication is an explicit action apart from the weekly metadata refresh and happens only from `main`.

## Exact revocation

```bash
cargo run --locked -p marketplace-tool -- revoke . marketplace/package-name 1.2.3
cargo run --locked -p marketplace-tool -- validate .
```

`revoke` derives the normalized digest from the published source and atomically appends the exact
reference to the revocation list. On the next build, the web catalog selects the newest
non-revoked version of each package and hides packages with no remaining versions. The language
index includes all non-revoked versions. Both use the same revocation list that the publisher signs.

While the source remains in the repository, the publisher still signs and verifies the original
ZIP and any detached icon. After publishing, verify the new `targets/marketplace/revocations.json`.
Each consumer must remember and enforce verified revocations even when a target is still available.

## Key custody

- Root: offline trust rotation only.
- Targets: signs top-level targets and delegation policy.
- Snapshot/timestamp: freshness and rollback protection.
- Publisher: signs only delegated `packages/<publisher>/*` targets.

Online key compromise requires stopping publication, rotating the affected role, publishing a higher metadata
version, and revoking every malicious exact package.
