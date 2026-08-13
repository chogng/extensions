# Distribution trust anchor

`trusted-root.json` is the public TUF root pinned into Zeta product resources. It authorizes separate
targets, snapshot, and timestamp signing keys. The `publishers/chogng` key is introduced by signed
top-level targets metadata and can only publish under `plugins/chogng/*`.

No private key belongs in this repository. The root private key is kept offline from GitHub Actions;
the four online keys are stored as repository secrets and materialized only in an ephemeral runner.

Root rotation is a deliberate product update. Do not replace this file without producing a valid TUF
root rotation and updating Zeta's pinned copy.
