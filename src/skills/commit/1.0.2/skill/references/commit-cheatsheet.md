# Conventional Commit Cheatsheet

## Type Selection

Use this order to disambiguate:

1. Use `fix` for correcting incorrect behavior.
2. Use `feat` for adding user-visible capability.
3. Use `refactor` for internal restructuring without behavior change.
4. Use `perf` for measurable performance work.
5. Use `docs` for documentation-only changes.
6. Use `test` for test-only additions or updates.
7. Use `build` for dependency/build-system/packaging changes.
8. Use `ci` for pipeline/workflow changes.
9. Use `chore` for maintenance not covered above.

## Scope Suggestions

- Use one stable module noun: `core`, `tui`, `connectors`, `auth`, `docs`.
- Prefer folder or crate name over ticket ID.
- Omit scope for cross-cutting or repository-wide changes.

## Subject Quality Checklist

- Start with an imperative verb.
- Keep it specific and concrete.
- Avoid filler words (`some`, `various`, `stuff`).
- Avoid punctuation at the end.
- Keep it concise (target <= 72 chars).

## Examples

- `feat(connectors): add manager and builtin runtime integration`
- `fix(auth): preserve token refresh on retry`
- `refactor(core): split permission validation pipeline`
- `docs(cli): clarify --sandbox and approval modes`
- `ci: pin rust toolchain for release workflow`
