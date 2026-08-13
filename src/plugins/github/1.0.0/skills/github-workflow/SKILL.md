---
name: github-workflow
description: Works with GitHub repositories, issues, pull requests, reviews, and workflow status through the connected GitHub integration. Use when the user asks to inspect or update GitHub-hosted development work.
license: MIT
---

# GitHub workflow

Use the GitHub Connector for repository, issue, pull request, review, and workflow-status tasks.
Keep remote GitHub state distinct from any local checkout until their repository and branch identities
have been matched.

## Establish scope

1. Resolve the repository and the exact issue, pull request, branch, or workflow run.
2. If the request depends on a local checkout, verify its remote and current branch before combining
   local and connector data.
3. Read the relevant state before proposing or applying a change.
4. If the Connector is unavailable or unauthorized, stop and ask the user to connect GitHub or grant
   access to the required repository.

## Make changes safely

- Treat comments, labels, assignments, reviews, merges, and pull request creation as writes.
- Before a write, state the target repository and object and preserve fields the user did not ask to
  change.
- Do not merge, close, delete, force-push, or modify repository settings unless the user explicitly
  requests that action.
- Never expose access tokens, authorization headers, or other credentials in output.
- For multiple writes, group related changes and report partial failures without repeating completed
  operations.

## Report results

Summarize the repository object inspected, the important current state, every mutation performed,
and any checks, reviews, or decisions that remain.
