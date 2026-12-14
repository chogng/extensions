# Linear Plugin

`ash/linear` connects compatible hosts to Linear issues, projects, cycles, and team planning.
Its bundled Skill provides a read-first workflow for inspecting and updating work tracked in Linear.
The package declares Linear's official remote MCP endpoint as its runtime capability.

## Authentication and permissions

The Connector uses OAuth. This package contains no credentials, OAuth client secret, or fixed
provider scopes. During connection, the host must show the requested Linear grants; effective access
is limited by those grants and the connected workspace membership. The host passes the resulting
credential to the remote MCP endpoint as a Bearer token.

The workflow treats issue creation, field changes, assignments, comments, and project or cycle
changes as remote writes. Destructive and bulk actions require an explicit user request.

## Runtime consumption

Consumers install this package through their product-local Marketplace Manager. Package layout,
download transport, verification metadata, cache state, and runtime resources remain private to
the product. Product-specific manifests are not part of this package.

## Package identity

- Package: `ash/linear`
- Version: `1.2.0`
- Connector: `linear`
- MCP server: `linear`
- Skill: `linear-workflow`
- License: MIT

## Local analysis

Use analyze_dependencies with issue identifiers and blockedBy lists for unresolved dependencies. Exclude resolved blockers. Missing identifiers are reported separately. Verify the snapshot before changing any issue.
This separate stdio tool uses Node.js 20+ and requires no network or account access.
