# Signed publishing pipeline

## Ownership

| Surface | Source of truth | Published result |
| --- | --- | --- |
| Package discovery | `src/<family>/<name>/<version>/plugin.json` | signed `marketplaceCatalog` and optional `marketplaceListing` |
| Package payload | `src/<family>/<name>/<version>/` | `targets/packages/<manifest-id>/<version>.zip` |
| Web catalog | latest listed, non-revoked manifest per ID | `catalog-data.json` |
| Language index | `language` `languages[]` declarations | signed `targets/marketplace/languages/index.json` |
| Revocations | `revocations/revocations.json` | `targets/marketplace/revocations.json` |
| Publisher policy | `policy/allowed-publishers.txt` | `publishers/<publisher>` delegations |
| Trust anchor | `distribution/trusted-root.json` | versioned TUF root metadata |
| Online keys | GitHub secrets | targets, delegated targets, snapshot, timestamp signatures |

See [submission guide](CONTRIBUTING.md#提交新版本) for family directories. The signed ID includes
the publisher registered for the source ID, so `ash/plugin-starter` yields a ZIP under `targets/packages/ash/plugin-starter/`.
Marketplace validation and publication require no consumer source tree, dependency, release status or pinned root.

## Plugin registration

Register each ID in [plugin-owners.json](policy/plugin-owners.json) with a `publisher` from
the [allowed list](policy/allowed-publishers.txt) and the reviewed `source` (`official` or
`thirdParty`). Verify upstream ownership independently of the publisher name. The publisher
compiles this map into the tool. Keep existing assignments stable. New official plugins
require an author and English and Simplified Chinese copy.

The signed listing and generated manifest use the UTC commit date of the version's
`plugin.json` for `updatedAt`. Local previews of uncommitted releases use the current UTC date.
The author manifest rejects `source` and `updated_at`. Set `show_download_count` to `false`
when the catalog should hide the download count.

## Discovery order

[Recommended packages](policy/recommended-packages.txt) lists one package ID per line.
Blank lines and comments starting with `#` are ignored. Each latest listed, non-revoked
release with localized copy receives its one-based `marketplaceListing.recommendationRank`
when selected. Other entries omit the field. Republish the signed catalog to change order
without altering package bytes or update dates. Clients sorting by date put missing dates last.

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

## Developer documentation

`npm run build:web` compiles the catalog and renders the Markdown guides into the ignored
`site/docs/` directory. It requires Node.js and Rust. Edit the Markdown linked from the
[developer guides](README.md#快速开始), then rerun the build to preview changes.
The page order and routes live in [docs.rs](tools/marketplace-tool/src/docs.rs).
The distribution builder and verifier render the same inputs independently of the local
preview.

## Local release rehearsal

Run the web build before building or verifying a distribution. Both commands read the
generated `site/catalog.js` from the checkout. Cargo tests and package validation can run
without the generated file.

```bash
npm ci
npm run build:web
```

Keep test or production keys outside the repository.

```bash
cargo run --locked -p marketplace-tool -- init-keys \
  /absolute/path/to/keys /absolute/path/to/trusted-root.json
cargo run --locked -p marketplace-tool -- build \
  . /absolute/path/to/keys /absolute/path/to/trusted-root.json dist 1
cargo run --locked -p marketplace-tool -- verify \
  . dist /absolute/path/to/trusted-root.json
```

`build` validates the sources and creates deterministic ZIPs, normalized package digests,
publisher delegations, the language index and the revocation target. Each version's manifest
supplies the English summary in `marketplaceCatalog.manifest.description`. When the source
contains localized copy, the same signed ZIP target carries both maps in `marketplaceListing`.
See the [v1 distribution contract](marketplace-distribution-api-v1.md#package-descriptions).

The publisher writes `catalog-data.json` from the latest non-revoked version of each ID. The site
uses its optional `homepage` and `showDownloadCount` settings. These fields stay out of the v1
wire manifest. The static `site/index.html` loads the generated data through `site/catalog.js`.

`verify` compares the generated data, script, stylesheet and static pages with the repository
sources. It then loads the result through `tough`, checks signatures, roles, target paths,
custom metadata, target bytes, revocations and one-to-one source identity.

## Automatic npm dependency updates

`Update npm dependencies` checks the public npm registry at 01:23 UTC on the first day
of each month and on manual dispatch from `main`. Only packages listed in
[policy/npm-dependencies.json](policy/npm-dependencies.json)
participate. The job reads npm metadata without installing or running upstream code.
It commits new directories locally, checks release history, validates the registry and
runs workspace and Python tests before a fast-forward push to `main`. The repository
must allow GitHub Actions to write to that branch. A concurrent push or a failed
check leaves the remote branch untouched. The next scheduled check retries.

The existing weekly `Publish Extensions` job signs and publishes additions. Dispatch
that workflow on `main` for an earlier release. The update job has no signing keys.

To enroll a third-party package, copy the matching policy entry. Use the manifest
ID as the key and specify the npm name, full bin mapping, Node range and license.
Choose one launcher per entry with a single double-quoted `"package@x.y.z"` pin.

- For an MCP plugin, set `server` to the service ID. Single services default to the plugin `id` unless `mcp_id` is present. Multiple services use the keys of `servers`. The local launcher must be under `./server/`.
- For a Skill, set `script` to `skills/<id>/scripts/<file>`.
- For a CLI plugin, set `cli` to the ID of a Node CLI in the manifest.

Playwright MCP and CLI use `versioning: patch` so a manifest-only update can retain the same npm pin.
The updater copies the highest release and preserves launcher permissions.

It updates the pin, manifest version and existing release date. Use exact npm pins or
backtick-quoted upstream versions in README.md, THIRD_PARTY_NOTICES.md and SKILL.md.
Tracking follows stable npm latest across major versions. Review compatibility
before enrolling tools that need tighter controls.

Run `python3 tools/update_npm_dependencies.py` to preview or append `--write` to generate
versions locally. Deprecation, changed runtime or license metadata, changed binaries,
non-stable tags and revocations at or above the local version stop the batch.
Review the upstream changes, publish a new compatible baseline if needed and
update the policy before resuming. Remove an entry to pause tracking.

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
cargo run --locked -p marketplace-tool -- check-history . origin/main
```

Run this after committing on the PR branch. Replace `origin/main` with the actual base revision. The gate selects
changed paths using `<base-revision>...HEAD`, so a new uncommitted release is outside the comparison.
New releases require Agent Plugins 1.0. Full validation verifies the archived catalog bytes and payload digests against `policy/archived-releases.sha256`. For new
official plugins it checks that the localized summary and overview include `en` and
`zh-CN`. Run `validate .` as well to check all source files, including uncommitted work.

The gate rejects replacement of any payload version root or catalog version manifest already present in the base,
removal of revocation tombstones, reuse of a revoked identity with different bytes, and ordinary trusted-root
edits. A published package may be removed only after its exact revocation tombstone has been added. A reviewed
root rotation may explicitly add `--allow-trust-root-rotation`; this flag does not make an invalid TUF rotation
valid.

## CI release

On pull requests, [the validation workflow](.github/workflows/validate.yml) selects checks from source and archived paths. Package changes run history checks and scoped validation. Language changes
also need the complete registry to detect conflicts with unchanged language declarations. Site changes
build the web assets and test catalog rendering. Each affected plugin with tests runs in a separate
read-only job. The publisher never invokes plugin tests.

Shared changes, merge queue entries and pushes to `main` run the full suite. The PR check uses the
`trust-root-rotation` label for reviewed root changes. Queue and main runs repeat the package
history checks under the same rotation policy as publication. New test suites under
`tests/plugins/<name>/` are discovered automatically. See [local checks](CONTRIBUTING.md#验证与测试).
Only full repository validation supplies the catalog, language index and revocations used by
`build` and `verify`.

`.github/workflows/publish.yml` publishes static TUF metadata and targets from `main` when manually dispatched,
and refreshes metadata weekly before expiration. Ordinary pushes run validation without publishing. Metadata
versions use repository-wide `GITHUB_RUN_ID`; timestamp expires after 14 days, snapshot after 30 days, and
targets/delegations after 90 days.

The same controlled run mirrors each package ZIP to a version-specific GitHub Release asset. Existing assets are
accepted only when their GitHub digest matches the freshly built ZIP; different bytes under the same package
identity fail publication. Repository administrators may remove an asset or release, but publication never
overwrites one. The generated catalog reads public Release download counts in the browser and falls back to the
Pages ZIP when the GitHub API is unavailable.

To reset one GitHub counter, manually run `Publish Extensions` with the `reset_download_count` input
set to an exact reference such as `ash/github@0.1.3`. The write-authorized workflow deletes and reuploads the same verified asset;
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
