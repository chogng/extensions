# Linear Plugin

`marketplace/linear` connects compatible hosts to Linear issues, projects, cycles, and team planning.
Its bundled Skill provides a read-first workflow for inspecting and updating work tracked in Linear.

## Authentication and permissions

The Connector uses OAuth. This package contains no credentials and fixes no provider scopes. During
connection, the host must show the requested Linear grants; effective access is limited by those
grants and the connected workspace membership.

The workflow treats issue creation, field changes, assignments, comments, and project or cycle
changes as remote writes. Destructive and bulk actions require an explicit user request.

## Package identity

- Package: `marketplace/linear`
- Version: `1.0.0`
- Connector: `linear`
- Skill: `linear-workflow`
- License: MIT
