---
name: linear-workflow
description: Works with Linear issues, projects, cycles, and team planning through the connected Linear integration. Use when the user asks to inspect, create, or update work tracked in Linear.
license: MIT
---

# Linear workflow

Use the Linear Connector for issue tracking, project planning, cycles, and team workflow tasks.

## Establish scope

1. Resolve the workspace and the relevant team, project, cycle, or issue.
2. Read current statuses, labels, members, and project context before proposing or applying changes.
3. Confirm ambiguous identifiers when similarly named teams, projects, or users would change the
   result.
4. If the Connector is unavailable or unauthorized, stop and ask the user to connect Linear or grant
   access to the required workspace.

## Make changes safely

- Treat issue creation, field changes, assignments, comments, project changes, and cycle changes as
  writes.
- Before a write, state the target object and preserve fields the user did not ask to change.
- Do not archive, delete, cancel, or bulk-move work unless the user explicitly requests that action.
- Never expose access tokens, authorization headers, or other credentials in output.
- For bulk updates, explain the selection rule, apply changes in bounded groups, and report partial
  failures without repeating completed operations.

## Report results

Summarize the workspace objects inspected, every mutation performed, and any unresolved ownership,
priority, scheduling, or dependency decision.

## Local analysis

Use analyze_dependencies with issue identifiers and blockedBy lists for unresolved dependencies. Exclude resolved blockers. Missing identifiers are reported separately. Verify the snapshot before changing any issue.
This separate stdio tool uses Node.js 20+ and requires no network or account access.
