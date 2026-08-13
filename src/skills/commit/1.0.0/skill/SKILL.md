---
name: commit
description: Draft and refine commit messages from git changes (Conventional Commits by default). Use when asked to commit, write commit subjects/bodies, choose type/scope/breaking markers, convert free-text summaries into commit format, or improve commit quality for changelog/release-note generation.
---

# Commit

## Overview

Produce clear, release-friendly commit messages using the Conventional Commits format.
Inspect changed files, infer likely type/scope, and draft one best commit message quickly.
Prefer a short subject plus a structured bullet-list body when the change spans multiple areas.
Match the number of body bullets to the real number of stable change themes instead of forcing a fixed template.
When users ask about PR readiness or recurring merge conflicts, include a pre-PR sync and rebase checklist.

## Workflow

0. Announce in one short line using `commit: <action>` before running any command (example: `commit: staged diff`).
1. Inspect the change set.
2. Choose the commit `type`.
3. Choose an optional `scope`.
4. Draft one best short imperative subject line.
5. For multi-area or higher-impact changes, add a bullet-list body that summarizes the main change buckets.
6. Decide the bullet count from the diff shape: merge only truly related churn, but do not collapse distinct subsystems just to stay short.
7. Add footer only when needed for breaking changes or other required metadata.
8. Validate length, clarity, and consistency.
9. If the user is about to open/update a PR, run the PR preflight checks below.

## Gather Context

Before running git inspection commands, send a concise progress line with the `commit:` prefix.
Do not run `git status` / `git diff` before that `commit:` announcement.

Run these commands in order:

```bash
git status --short
git diff --staged --name-only
git diff --staged
```

If no staged changes exist, inspect working-tree diffs:

```bash
git diff --name-only
git diff
```

Use [commit-cheatsheet.md](references/commit-cheatsheet.md) to map change intent to `type`.

## PR Preflight (Conflict Avoidance)

Use this when the user asks how to avoid PR conflicts or asks for a pre-PR checklist.

Feature-branch flow:

```bash
git fetch origin
git rebase origin/main
# resolve conflicts if any, then:
git push --force-with-lease
```

Guidance:

- Rebase against `origin/main`, not stale local `main`.
- If the branch was never pushed before, regular `git push` is fine.
- If `main` moves again before merge, repeat `fetch + rebase` once more.

Direct-on-main flow (single-developer mode):

```bash
git switch main
git pull --ff-only
```

Then commit and push on `main` directly.

## Draft Rules

- Format: `<type>(<scope>)?: <subject>`
- Breaking change: `<type>(<scope>)!: <subject>` plus `BREAKING CHANGE:` in body/footer
- Subject:
  - Use imperative verb: `add`, `fix`, `refactor`, `remove`
  - Keep lowercase unless proper noun/acronym
  - Avoid trailing period
  - Target <= 72 characters
- Scope:
  - Use the smallest stable module name (`auth`, `connectors`, `tui`, `docs`)
  - Omit scope when cross-cutting or unclear
- Body:
  - For small, localized changes, a single-line commit message is acceptable
  - For changes that touch multiple subsystems or concern multiple themes, prefer a body by default
  - Prefer flat bullet lines starting with `- `
  - Each bullet should describe one stable area of change, not file-by-file churn
  - Keep bullets short, concrete, and parallel in style
  - Use as many bullets as the change actually needs; do not force exactly 3 bullets
  - As a default heuristic, prefer about 2-6 bullets for broader changes
  - Use fewer bullets when themes naturally merge; use more when distinct subsystems changed and collapsing them would hide meaning
  - Avoid filler bullets that only restate the subject

## Message Templates

Single line:

```text
type(scope): short imperative summary
```

With body:

```text
type(scope): short imperative summary

- add knowledge base document metadata and view flow updates
- refactor fetch parsing into listing, raw metadata, normalization, and site-specific layers
- extract Nature figure image URLs and full-size links
```

With body for broader changes:

```text
type(scope): short imperative summary

- add splitview, gridview, and sash primitives for pane resizing
- reconcile reader layout trees and persist sidebar sizing state
- add figure resize behavior inside the editor surface
- refresh date range picker interactions and visual states
- expand settings and model routing controls for LLM providers
```

Breaking change:

```text
type(scope)!: short imperative summary

BREAKING CHANGE: describe what changed and how to migrate.
```

## Script

Use the helper when a fast first draft is enough:

```bash
bash scripts/suggest_commit.sh --staged
bash scripts/suggest_commit.sh --working-tree
bash scripts/suggest_commit.sh --files "src/app.ts,src/auth.ts"
```

Use overrides when needed:

```bash
bash scripts/suggest_commit.sh --files "docs/install.md" --type docs
bash scripts/suggest_commit.sh --files "src/api.ts" --type feat --scope api --breaking
```

## Response Style

When asked to propose commit messages:

0. During execution progress updates, keep lines terse with a `commit: ...` prefix (for example: `commit: staged diff`, `commit: stage core/bin`, `commit: commit feat(core): ...`).
1. Provide exactly 1 best commit message by default.
2. For small changes, a single subject line is fine.
3. For broader changes, default to `subject + bullet-list body` instead of a prose body.
4. Choose the number of bullets from the actual thematic surface area of the diff, not from a fixed template.
5. Explain briefly why it fits (`type`, `scope`, and semantics).
6. Provide multiple alternatives only when the user explicitly asks.
7. Ask for missing intent only when type cannot be inferred safely.
8. If the user mentions PR conflicts, provide the exact preflight commands from the PR Preflight section.
