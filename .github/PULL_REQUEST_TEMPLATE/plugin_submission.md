## Plugin release

- Plugin ID:
- Version:
- Publisher:
- Contributions: <!-- Skills / MCP / Connector / Assets / Editor Extension -->

## What it does

<!-- Explain the user outcome, activation conditions, and important limitations. -->

## Permission review

<!-- List every workspace, network, and process permission. Write "None" when permissions is empty. -->

## Supply-chain checklist

- [ ] I started from `templates/plugin` or reconciled every difference with the current contract.
- [ ] The directory is `plugins/<publisher>/<name>/<version>` and matches manifest ID/version.
- [ ] This exact version has never been published with different content.
- [ ] The package contains no token, cookie, private key, credential, or user data.
- [ ] Every contribution path is package-relative and every permission is necessary.
- [ ] README, license, compatibility, inputs, side effects, and limitations are documented.
- [ ] `cargo fmt --all -- --check` passes.
- [ ] `cargo test --locked --workspace` passes.
- [ ] `cargo clippy --locked --workspace --all-targets -- -D warnings` passes.
- [ ] `cargo run --locked -p marketplace-tool -- validate .` passes.
- [ ] `cargo run --locked -p marketplace-tool -- check-history . origin/main` passes.

## Verification output

```text
Paste the validator summary here.
```
