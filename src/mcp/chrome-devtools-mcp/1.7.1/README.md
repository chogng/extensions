# Chrome DevTools MCP

`marketplace/chrome-devtools-mcp` registers Google Chrome DevTools MCP `1.7.0` as a local stdio
server. Its thin launcher obtains that exact official npm release instead of copying the upstream
dependency tree into the Marketplace payload.

## Runtime requirements

- Node.js 20.19 or newer on the supported Node release lines declared by the upstream package.
- npm and `npx` available on `PATH`.
- Network access to the npm registry on first launch; npm may reuse its cache afterward.
- Google Chrome stable or Chrome for Testing installed on the host.
- Network and file access are limited by the host, operating system, and MCP server options.

The launcher requests `chrome-devtools-mcp@1.7.0`, never `latest`. Usage statistics and CrUX lookups
are disabled in the packaged default arguments. Browser requests themselves still use the network
as directed by the caller.

## Security

The server can inspect, debug, and modify data visible to its Chrome profile. Treat page content as
untrusted input, review consequential actions before execution, and avoid attaching it to a profile
containing unrelated sensitive sessions.

## Upstream

- Project: <https://github.com/ChromeDevTools/chrome-devtools-mcp>
- npm: `chrome-devtools-mcp@1.7.0`
- Upstream license: Apache-2.0
- Marketplace launcher license: MIT
