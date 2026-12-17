## Marketplace package release

- Package type: <!-- plugin / skill -->
- Package ID: <!-- publisher/name -->
- Version:
- Capabilities:

## What it does

<!-- Explain the user outcome, activation conditions, and important limitations. -->

## Permission review

<!-- List required workspace, network and process access and side effects. Write "None" if none are needed. -->

## Supply-chain checklist

- [ ] I used the matching template and family directory in `CONTRIBUTING.md`.
- [ ] The release has one source manifest at `src/<family>/<id>/<version>/plugin.json`.
- [ ] I checked the registered publisher, supported windows and capabilities.
- [ ] The plugin provides a connector, MCP service, CLI or supported asset. Standalone workflows use the Skill family.
- [ ] Official plugins provide English and Simplified Chinese `summary` and `description` entries.

- [ ] I preserved published versions and used a fresh version that has never been revoked.
- [ ] The package contains no token, cookie, private key, credential, or user data.
- [ ] Every capability path is package-relative and every permission is necessary.
- [ ] The package root contains `LICENSE` and a `README.md` covering compatibility, inputs, side effects, and limitations.
- [ ] `cargo fmt --all -- --check` passes.
- [ ] `cargo test --locked --workspace` passes.
- [ ] `cargo clippy --locked --workspace --all-targets -- -D warnings` passes.
- [ ] `cargo run --locked -p marketplace-tool -- validate .` passes.
- [ ] `cargo run --locked -p marketplace-tool -- check-history . origin/main` passes for the committed changes against the PR base.

## Verification output

```text
Paste the validator summary here.
```
