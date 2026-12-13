# GitHub

Use `ash/github` to inspect repositories, work on issues and pull requests, and check CI.
The `github-workflow` Skill works with a host's native GitHub tools or the GitHub MCP server.
For example, ask which checks failed on a pull request, or ask to add a label to an issue while
keeping its other labels.

## Connections

Hosts with native GitHub tools can bundle the Skill and use their existing account connection.
This path needs no GitHub CLI or additional MCP connection. The host supplies the native tools.

For MCP access, connect the `github` OAuth connector in the host. The connector points to GitHub's
[remote MCP server](https://api.githubcopilot.com/mcp/). The host displays the requested grants
and sends the credential to that endpoint. The package contains no credentials or fixed scopes.
The connected account, grants and repository or organization policy determine access.

## Permissions

Loading the Skill grants no access. The host controls which tools are available and approves
operations. Review the target repository and object before requesting a change. Comments, label
changes, assignments, reviews and pull request creation all modify GitHub.

## Distribution

This MIT-licensed package includes the `github` connector, the `github` MCP configuration and the
`github-workflow` Skill. A host that bundles the Skill can pin a reviewed package version and
copy `skills/github-workflow/SKILL.md` together with `LICENSE`. Updating the connector or installing
the package does not change the host's bundled copy.

## Local analysis

Use summarize_checks with the latest check runs for one commit. It groups supplied runs locally. Verify required checks and merge policy separately. It never decides mergeability.
This separate stdio tool uses Node.js 20+ and requires no network or account access.
