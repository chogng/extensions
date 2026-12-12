## Marketplace package release

- Package type: <!-- plugin / skill / mcp / language / editor / theme / localization -->
- Source: <!-- official / thirdParty -->
- Package ID: <!-- publisher/name -->
- Version:
- Capabilities:

## What it does

<!-- Explain the user outcome, activation conditions, and important limitations. -->

## Permission review

<!-- List required workspace, network and process access and side effects. Write "None" if none are needed. -->

## Supply-chain checklist

- [ ] I used the matching template and family directory in `docs/package-authoring.md`.
- [ ] The payload at `src/<family>/<name>/<version>/` matches the schema 2 manifest at
      `catalog/<family>/<name>/<version>.json`.
- [ ] I checked `packageType`, publisher, `source`, `uiTargets` and capabilities against the actual package.
- [ ] A Plugin declares a `connector` or `mcp`. Standalone workflows use the Skill family.
- [ ] The version manifest contains all Marketplace copy and display settings. For official Plugins
      both `description` and `overview` include `en` and `zh-CN`.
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
