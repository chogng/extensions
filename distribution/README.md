# Distribution trust anchor

`trusted-root.json` is public TUF root metadata. Marketplace itself publishes it; each consumer independently
chooses whether and how to pin it. No consumer repository is the authority for this file.

Root private material never belongs in this repository or CI. Online targets, snapshot, timestamp and publisher
keys are ephemeral runner inputs. Publisher delegations are generated from `policy/allowed-publishers.txt` and may
sign only `packages/<publisher>/*`.

Each [package family](../CONTRIBUTING.md#提交新版本) uses the manifest at
`src/<family>/<name>/<version>/plugin.json`. Older releases retain their archived manifests under `catalog/`.
The publisher derives the ZIP target path `packages/<manifest-id>/<version>.zip` from that
manifest. The ID includes the publisher namespace.

Static hosts receive both TUF's percent-encoded delegated metadata filename and an identical nested path alias.
The alias is transport compatibility only; the signed role remains `publishers/<publisher>`.

For packages with MCP capabilities, the signed ZIP target also carries `marketplaceMcpDownloads`. Each
entry lists one dependency's alternative artifacts with `target`, `sha256` and optional
`sizeBytes`. A consumer selects its platform or `any`, counts a digest once, and adds
only missing archives to the signed ZIP length. An empty array means no extra managed
downloads. Missing metadata, unsupported platforms or unknown missing lengths do not
justify displaying the ZIP length as a complete download estimate. Bundled archives
are already in the ZIP. These hints never authorize a download or replace a runtime lock.

To record a new length in `policy/mcp-archive-sizes.json`, measure the exact compressed
archive and verify its SHA-256 against the lock before adding the digest and byte count.
The publisher reads this index offline and never runs a plugin or fetches its dependencies.

The top-level signed target `marketplace/languages/index.json` is the browseable language index. It is generated
from `language` catalog `languages[]` declarations, so it lists only languages actually provided by
published Language packages and cannot drift from the signed package metadata.

The static `index.html` loads `catalog-data.json`, generated from each package's latest
non-revoked version. The verifier checks both against repository sources. The website can
resolve GitHub Release mirrors for public download counts and falls back to the Pages ZIP.
The [version manifest](../templates/plugin/README.md#清单与素材检查) supplies all copy and display options.

For each signed ZIP target, the publisher derives the English summary and optional localized
`marketplaceListing` from that exact version. Consumers use the
[signed v1 catalog](../docs/marketplace-distribution-api-v1.md#package-descriptions) for discovery.
