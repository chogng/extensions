# Signed publishing pipeline

Source submissions and generated distribution files have separate owners:

| Surface | Source of truth | Published result |
| --- | --- | --- |
| Plugin content | `plugins/<publisher>/<name>/<version>/` | immutable ZIP target |
| Revocations | `revocations/revocations.json` | `targets/zeta/revocations.json` |
| Trust anchor | `distribution/trusted-root.json` | pinned in Zeta; emitted as versioned root metadata |
| Online roles | GitHub Actions secrets | targets, delegated targets, snapshot, timestamp metadata |

The `dist/` directory is generated and ignored. Never hand-edit it or commit a generated
Marketplace catalog. Zeta projects the signed TUF discovery metadata in memory and materializes only
the exact package selected for installation or update.

## Local release rehearsal

Use protected signing material outside the repository:

```bash
cargo run --locked -p marketplace-tool -- build \
  . /absolute/path/to/keys distribution/trusted-root.json dist 1
cargo run --locked -p marketplace-tool -- verify \
  . dist distribution/trusted-root.json
```

`build` validates every submission, writes deterministic ZIPs, computes Zeta's normalized package
digest, preserves the v1 `zetaPlugin` exact identity metadata, adds a separate `zetaCatalog` manifest
and package-statistics projection, creates the exact `publishers/<publisher>` delegation, and signs all
TUF roles. Keeping discovery in a separate custom field lets existing strict clients ignore the new
metadata while newer clients avoid prefetching ZIPs. `verify` routes the result through Zeta's real
`RemotePluginMarketplace`; a wrong role, target path, manifest identity, digest, signature, revocation
document, or archive fails before deployment.

Manifest schema additions must ship in Zeta before a Plugin using them reaches Marketplace `main`.
In particular, `declarativeExtensions[]` requires Zeta commit
`9f3317b6b66e6667d156b0331a3d0f7df75eb6f1` or a descendant. This repository pins that exact parser
for validation, but deployment order remains an operator responsibility: merge/release the Zeta
consumer first, then merge the Marketplace submission. Older consumers remain fail-closed rather
than silently ignoring an unknown contribution.

## CI release

`.github/workflows/publish.yml` builds and deploys the static repository to GitHub Pages on every
accepted `main` change and weekly to refresh expirations. It uses `GITHUB_RUN_NUMBER` as the monotonic
metadata version. Renaming or replacing this workflow requires preserving that monotonic sequence;
resetting versions would be rejected by clients that have observed a newer snapshot.

Metadata lifetimes are 14 days for timestamp, 30 days for snapshot, and 90 days for targets and the
publisher delegation. Weekly refresh keeps the repository available while preserving fail-closed
expiration behavior.

## Key custody

- Root key: offline from CI; used only for planned root rotation.
- Targets key: signs top-level targets and publisher delegation policy.
- Snapshot and timestamp keys: online metadata freshness roles.
- `chogng` publisher key: signs only `plugins/chogng/*` targets.

Compromise of any online key requires stopping the workflow, rotating the affected role through a
trusted metadata update, publishing a newer version, and revoking any malicious exact package refs.
