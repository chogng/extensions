# JSON Language Support

This package contributes JSON, JSON with Comments, JSON Lines, and code-snippet language metadata,
editor configuration, and TextMate grammars. It also carries the VS Code TypeScript package's JSON
file associations for tsconfig, jsconfig, and .tsbuildinfo files so those associations remain
available without coupling the TypeScript package to JSON assets.

The language assets are pinned to Microsoft VS Code revision
bf87d753ddcdf83c55be90e8b0b8cd7a14247685. This package provides static editor assets only; JSON
language-server execution is intentionally left to a separate consumer package.
