# Code Review

`chogng/code-review` adds a focused review workflow to Zeta. It inspects a concrete diff and reports
only actionable defects that the author can fix, ordered by severity.

The Plugin is Skills-only. It requests no permissions, credentials, executables, connectors, or MCP
servers. The Skill works with the files and repository context the user has already made available to
Zeta.

## Use it

Ask Zeta to review the current change, branch, commit, or pull request. Give it the intended behavior
or acceptance criteria when those are not already documented in the repository.

The review returns findings first. Each finding identifies the affected code, explains the concrete
failure mode, and suggests the smallest useful direction for a fix. If no actionable defect is found,
the review says so and calls out any remaining verification gap.

## Package identity

- Plugin: `chogng/code-review`
- Version: `0.1.0`
- Skill: `code-review`
- License: MIT
