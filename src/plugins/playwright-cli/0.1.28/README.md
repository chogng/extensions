# Playwright CLI

`ash/playwright-cli` provides a CLI entrypoint at `cli/playwright-cli.cjs` and a terminal-first browser automation workflow built around
Playwright CLI snapshots and stable element references. It covers navigation, form interaction,
screenshots, traces, tabs, extraction, and UI-flow debugging.

Use Node.js 20+ with npm, npx and a browser. Windows uses npm bundled beside
node.exe. The first invocation of `@playwright/cli@0.1.26` needs npm registry access.
Later runs can reuse the npm cache. See `skills/playwright/SKILL.md` for examples.

The Skill includes material derived from Microsoft's `playwright-cli` project; attribution and the
Apache-2.0 license are preserved in the payload.

## Package identity

- Package: `ash/playwright-cli`
- Skill: `playwright`
- License: Apache-2.0

Ash maintains this distribution. The original authors and licenses are credited in the bundled files.
