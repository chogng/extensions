# Example Language

This payload contains static language metadata, grammar, and snippets under `language/`.

An LSP-enabled Language package may additionally include an executable under `server/` and declare
an `executable` capability in its catalog manifest. Optional consumer launch metadata belongs in
`.marketplace/consumers/<consumer>.json` and is referenced by the catalog manifest.
