---
name: code-review
description: Reviews a concrete code change for correctness, regressions, security risks, and missing tests. Use when the user asks to review a diff, branch, commit, pull request, patch, or uncommitted changes.
license: MIT
---

# Code review

Review the change as a defect-finding exercise. Optimize for issues the author will want to fix
before merging, not for restating the patch or enforcing personal style preferences.

## Establish the review boundary

1. Identify the exact diff or change set requested by the user.
2. Read the repository instructions that govern every affected file.
3. Determine the intended behavior from the request, tests, documentation, and nearby callers.
4. Inspect enough surrounding code to understand ownership, invariants, error handling, and lifecycle.

Do not silently widen a review from the requested change to unrelated existing code. Existing defects
matter only when the change introduces, exposes, or materially worsens them.

## Inspect the change

For each affected path, check:

- correctness across normal, boundary, and failure paths;
- compatibility with existing callers, stored state, protocols, and public interfaces;
- authorization, trust, secret handling, injection, and unsafe input boundaries;
- concurrency, ordering, cancellation, cleanup, and retry behavior where applicable;
- data loss, rollback, migration, and partial-failure behavior;
- whether tests exercise the behavior that could regress rather than implementation trivia.

Trace values and state across module boundaries. Do not infer safety from a function name or a happy
path test when the implementation permits a contradictory state.

## Decide what is a finding

Report an issue only when all of these are true:

1. The change causes or enables a concrete incorrect behavior, regression, security risk, or important
   test gap.
2. The issue is independently actionable and can be explained without speculation.
3. The severity matches the realistic impact and likelihood.
4. The finding identifies the smallest code range that demonstrates the problem.

Do not report formatting, naming, optional refactors, or broad architectural preferences unless a
repository rule makes them correctness requirements. Consolidate findings that share one root cause.

## Verify before reporting

Use focused tests, type checks, linters, or a minimal reproduction when they are available and safe.
Re-read every candidate finding against the final diff. Remove claims contradicted by a caller,
guard, test, generated contract, or documented constraint.

## Output

Lead with findings ordered by severity. For each finding provide:

- a short severity-tagged title;
- the file and tight line range;
- the concrete input, state, or sequence that triggers the defect;
- the resulting impact and the relevant invariant;
- a concise fix direction when it clarifies the issue.

After the findings, add a short summary only when useful. If there are no actionable findings, say so
explicitly and mention any tests or runtime behavior that could not be verified.
