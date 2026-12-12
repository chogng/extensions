# Official plugin catalog imports

The default import configuration reads the Claude, Codex, and xAI official plugin
catalogs at exact Git commits. It selects a small initial set of redistributable
skills; it does not mirror every plugin or claim compatibility with those products.
All imported packages use the configured publisher namespace and `thirdParty`
provenance. An official catalog can contain third-party plugins.

```bash
python3 tools/import_plugin_catalogs.py .
python3 -m unittest discover -s tools -p 'test_import_plugin_catalogs.py'
cargo run --locked -p marketplace-tool -- validate .
```

The importer handles Claude's string paths, Codex's `source: local`, xAI's
`type: local`, and exact pinned `url` or `git-subdir` sources. It checks catalog
membership and availability before importing. It copies the selected `skills/`
directory and its supporting files. It copies the file selected by `licensePath` to
the package root as `LICENSE`. Repeating an import preserves the original catalog
if the legacy `license` field is the only difference and all payload files still match.
The existing Rust validator checks every generated package before it enters this
repository. No upstream setup command, Git hook, plugin command, or script is run.

The first selection is Claude's Frontend Design, the Verification Before Completion skill from
Superpowers in the Codex directory, and Cloudflare Workers Best Practices in the
xAI directory. Package names include the directory and plugin identity so results
from different catalogs remain distinct. The display name and description retain
the catalog label for searches in any consumer, including Ash Settings.

Each payload includes `SOURCE.json` with both the catalog and plugin commit pins.
The upstream Skill contents are preserved. Package README files explain that the
package contains one Skill, not its whole upstream Plugin. Commands, Hooks,
authentication, MCP connections, sibling Skills, and product-only components are
not converted into working capabilities by this importer.

To extend or update imports, review the upstream catalog entry, select a
self-contained Skill and its redistribution license, and add an `imports[]` entry.
For remote plugins, the catalog must provide a full `sha`; moving refs alone are
rejected. Update the catalog `commit` and choose a new package `version` when any
imported bytes change. Identical repeated imports are retained, and a conflict is
reported before any selected package is written. Revoked identities are rejected
even after their payload and catalog have been removed; a new version is required.
Published versions are never overwritten.

After review, use the existing [signed publishing pipeline](../docs/publishing.md).
The importer neither signs packages nor writes to GitHub. The distribution format,
trust root, consumer installation API, and publisher policy remain unchanged.
