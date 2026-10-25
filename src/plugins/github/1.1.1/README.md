# GitHub Plugin

`marketplace/github` connects compatible hosts to GitHub repositories, issues, pull requests,
reviews, and workflow status. Its bundled Skill provides a read-first workflow for inspecting and
updating GitHub development work. The package declares GitHub's official remote MCP endpoint as its
runtime capability.

## Authentication and permissions

The Connector uses OAuth. This package contains no credentials, OAuth client secret, or fixed
provider scopes. During connection, the host must show the requested GitHub grants; effective access
is limited by those grants, the connected account, and repository or organization policy. The host
passes the resulting credential to the remote MCP endpoint as a Bearer token.

The workflow treats comments, labels, assignments, reviews, merges, and pull request creation as
remote writes. Destructive or repository-wide actions require an explicit user request.

## Runtime consumption

Consumers install this package through their product-local Marketplace Manager. Package layout,
download transport, verification metadata, cache state, and runtime resources remain private to
the product. Product-specific manifests are not part of this package.

## Package identity

- Package: `marketplace/github`
- Version: `1.1.0`
- Connector: `github`
- MCP server: `github`
- Skill: `github-workflow`
- License: MIT
