# Playwright

`marketplace/playwright-browser` registers Microsoft Playwright MCP `0.0.87` as a local stdio server.
Its thin launcher obtains that exact official npm release instead of copying the upstream dependency
tree into the Marketplace payload.

## Runtime requirements

- Node.js 20 or newer.
- npm and `npx` available on `PATH`. On Windows use Node with its bundled npm
  (`node_modules/npm/bin/npx-cli.js` beside `node.exe`).
- Network access to the npm registry on first launch; npm may reuse its cache afterward.
- Google Chrome installed on the host. This package selects the system Chrome channel so that no
  browser binary needs to be downloaded during package installation.
- Network and file access are limited by the host, operating system, and MCP server options.

The launcher requests `@playwright/mcp@0.0.87`, never `latest`.

## Security

Browser contents are untrusted input. The server can navigate, submit forms, download files, and
read page content visible to its browser profile. Review consequential actions before execution and
do not use a profile containing sensitive sessions unless the task requires them.

## Upstream

- Project: <https://github.com/microsoft/playwright-mcp>
- npm: `@playwright/mcp@0.0.87`
- Upstream license: Apache-2.0
- Marketplace launcher license: MIT
