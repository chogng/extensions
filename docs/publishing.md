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

Before reviewing a release PR, also compare it with the target branch:

```bash
cargo run --locked -p marketplace-tool -- check-history . origin/main
```

This rejects every change below a Plugin version directory that already exists in the base revision,
rejects removal of an exact revocation tombstone, and blocks ordinary trusted-root edits. A planned
root rotation uses `--allow-trust-root-rotation` only after the PR has the maintainer-controlled
`trust-root-rotation` label and the new root is already pinned on Zeta `main`.

Manifest schema additions must ship in Zeta before a Plugin using them reaches Marketplace `main`.
In particular, `declarativeExtensions[]` requires Zeta commit
`9f3317b6b66e6667d156b0331a3d0f7df75eb6f1` or a descendant. This repository pins that exact parser
for validation, but deployment order remains an operator responsibility: merge/release the Zeta
consumer first, then merge the Marketplace submission. Older consumers remain fail-closed rather
than silently ignoring an unknown contribution.
Validation CI enforces this ordering: all Zeta git dependencies must pin one exact revision already
contained by `chogng/zeta` `main`, and this repository's trusted root must be byte-identical to the
root bundled on Zeta `main`. A Marketplace PR that uses a newer schema therefore remains
intentionally blocked until its companion Zeta consumer PR merges.
If the consumer PR is squash-merged, update every Zeta `rev` in `Cargo.toml` to the resulting
released `main` commit and refresh `Cargo.lock`; a feature-branch commit that is no longer an
ancestor of `main` is intentionally not accepted as release evidence.

## CI release

`.github/workflows/publish.yml` builds and deploys the static repository to GitHub Pages on every
accepted `main` change and weekly to refresh expirations. It uses repository-wide `GITHUB_RUN_ID` as
the monotonic metadata version, avoiding the per-workflow counter reset caused by renaming a workflow.
Any replacement release system must still publish a version greater than every version clients may
have observed.

Metadata lifetimes are 14 days for timestamp, 30 days for snapshot, and 90 days for targets and the
publisher delegation. Weekly refresh keeps the repository available while preserving fail-closed
expiration behavior.

The signing job runs in the `marketplace-production` GitHub environment. Configure the targets,
snapshot, timestamp, and `chogng` publisher secrets there (or as repository secrets visible to that
environment), and require reviewer approval for production when the repository plan supports it.
The root private key remains offline. CI checks for missing secrets before decoding them and erases
materialized online key files after the build attempt.

Repository settings protect `main`: changes require a pull request with the up-to-date `validate`
check, unresolved review conversations block merge, administrators cannot bypass the rule, and
force-push or branch deletion is disabled. The `marketplace-production` environment additionally
admits only the `main` branch; the current private-repository plan does not expose environment
reviewer protection, so the workflow must not claim that a second approval gate exists.

## Exact package revocation

Do not hand-calculate or hand-edit a package digest. From a clean branch based on current `main`, run:

```bash
cargo run --locked -p marketplace-tool -- revoke . chogng/plugin-name 1.2.3
cargo run --locked -p marketplace-tool -- validate .
cargo run --locked -p marketplace-tool -- check-history . origin/main
```

`revoke` loads the immutable source package through Zeta, calculates its normalized digest, and
atomically inserts the exact ref into `revocations/revocations.json`. Revocations are append-only;
the history gate rejects deleting an existing tombstone. Merge the emergency PR, confirm the Pages
deployment contains the updated `targets/zeta/revocations.json`, then verify an affected Zeta profile
records the durable tombstone. Removing a source entry later is not a recovery mechanism.

## Key custody

- Root key: offline from CI; used only for planned root rotation.
- Targets key: signs top-level targets and publisher delegation policy.
- Snapshot and timestamp keys: online metadata freshness roles.
- `chogng` publisher key: signs only `plugins/chogng/*` targets.

Compromise of any online key requires stopping the workflow, rotating the affected role through a
trusted metadata update, publishing a newer version, and revoking any malicious exact package refs.
