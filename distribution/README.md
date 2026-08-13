# Distribution trust anchor

`trusted-root.json` is the public TUF root pinned into Zeta product resources. It authorizes separate
targets, snapshot, and timestamp signing keys. The `publishers/chogng` key is introduced by signed
top-level targets metadata and can only publish under `plugins/chogng/*`.

No private key belongs in this repository. The root private key is kept offline from GitHub Actions;
the four online keys are stored as repository secrets and materialized only in an ephemeral runner.

Root rotation is a deliberate product update. Do not replace this file without producing a valid TUF
root rotation and updating Zeta's pinned copy.

Published delegated metadata keeps both the TUF percent-encoded filename and an identical nested
path alias because static HTTP hosts decode `%2F` before file lookup. The alias is transport
compatibility only; the signed delegated role remains exactly `publishers/chogng`.
