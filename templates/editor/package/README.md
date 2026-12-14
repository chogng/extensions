# Example Editor

Keep the standard extension directory and its public `package.json` inside `editor/`.
Add the implementation and resources required by the target editor host before publishing.
The registry validates, archives, and signs this directory without interpreting its manifest
fields, contributions, runtime sidecars, or activation behavior.

Native implementations may also declare executable capabilities in the registry extension in `plugin.json`. Each executable
needs a packaged file and an explicit `runtime` of `direct` or `node`. The consuming product owns
compatibility checks, permission grants, loading, activation, and process lifetime.

Do not add catalog `consumers` or `.marketplace/consumers/` metadata to this package.
