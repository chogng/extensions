# Signed publishing pipeline

Source submissions and generated distribution files have separate owners:

| Surface | Source of truth | Published result |
| --- | --- | --- |
| Plugin content | `plugins/<publisher>/<name>/<version>/` | immutable ZIP target |
| Revocations | `revocations/revocations.json` | `targets/zeta/revocations.json` |
| Trust anchor | `distribution/trusted-root.json` | pinned in Zeta; emitted as versioned root metadata |
| Online roles | GitHub Actions secrets | targets, delegated targets, snapshot, timestamp metadata |

The `dist/` directory is generated and ignored. Never hand-edit it or commit a generated
`.zeta-marketplace/marketplace.json`; Zeta creates that local snapshot only after verifying the
remote repository and every package.

## Local release rehearsal

Use protected signing material outside the repository:

```bash
cargo run --locked -p marketplace-tool -- build \
  . /absolute/path/to/keys distribution/trusted-root.json dist 1
cargo run --locked -p marketplace-tool -- verify \
  . dist distribution/trusted-root.json
```

`build` validates every submission, writes deterministic ZIPs, computes Zeta's normalized package
digest, creates the exact `publishers/<publisher>` delegation and signs all TUF roles. `verify` routes
the result through Zeta's real `RemotePluginMarketplace`; a wrong role, target path, manifest identity,
digest, signature, revocation document, or archive fails before deployment.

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
