# Package sources

Each version pairs an immutable payload at `src/<family>/<name>/<version>/` with one
manifest at `catalog/<family>/<name>/<version>.json`. Use the
[template and family table](../docs/package-authoring.md) to choose the directory.

Keep Marketplace copy and display settings in the manifest. To update either the payload
or the manifest, create a new SemVer pair and preserve the published version.
