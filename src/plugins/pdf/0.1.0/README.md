# PDF

Install PDF in the Ash Agent Window to read saved pages, check charts and change standard annotations. The built-in preview works independently. This plugin uses managed Node.js 20 or later and Ash's shared PDFium worker. It needs no npm packages, Python environment or network access.

Read a page before editing. Pass the returned SHA-256 with the edit. A changed file must be read again. The tools operate on saved bytes. Unsaved preview changes remain in the editor.

The stdio MCP server validates the request, invokes the shared worker, and returns text and optional PNG content. It can reduce image resolution to fit the MCP response limit. The plugin requires Ash's file tool contract. Ash supplies a reviewed snapshot and a temporary output slot for writes. Ash checks the original revision and approval before saving. Uninstalling this plugin leaves the preview and shared runtime available.
