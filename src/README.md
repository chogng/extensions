# Package sources

Each new release includes its Agent Plugins manifest at
`src/<family>/<name>/<version>/plugin.json`. Use the
[template and family table](../docs/package-authoring.md) to choose the directory.

Keep Marketplace copy and display settings in the manifest. To update either the payload
or the manifest, create a new SemVer directory and preserve the published version.
