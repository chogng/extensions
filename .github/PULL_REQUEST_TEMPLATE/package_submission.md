## Marketplace package release

- Package type: <!-- plugin / skill / mcp / language / theme -->
- Source: <!-- official / thirdParty -->
- Package ID:
- Version:
- Publisher:
- Contributions: <!-- Skills / MCP / Connector / Assets / Language / LSP / Theme -->

## What it does

<!-- Explain the user outcome, activation conditions, and important limitations. -->

## Permission review

<!-- List every workspace, network, and process permission. Write "None" when permissions is empty. -->

## Supply-chain checklist

- [ ] I started from the matching template or reconciled every difference with the current contract.
- [ ] Plugin packages use `src/plugins/<name>/<version>` and
      `catalog/plugins/<name>/<version>.json`.
- [ ] Skills use `src/skills/<name>/<version>` and `catalog/skills/<name>/<version>.json`.
- [ ] MCPs use `src/mcp/<name>/<version>` and `catalog/mcp/<name>/<version>.json`.
- [ ] Languages use `src/languages/<name>/<version>` and `catalog/languages/<name>/<version>.json`.
- [ ] Themes use `src/themes/<name>/<version>` and `catalog/themes/<name>/<version>.json`.
- [ ] `packageType` matches the selected package family; only Languages declare `languages[]`.
- [ ] A Plugin declares a `connector` or `mcp`; a Skill-only package uses the Skill family.
- [ ] `source` is exactly `official` or `thirdParty`; it is not used as the publisher namespace.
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
