# GitHub Plugin

`marketplace/github` connects compatible hosts to GitHub repositories, issues, pull requests,
reviews, and workflow status. Its bundled Skill provides a read-first workflow for inspecting and
updating GitHub development work.

## Authentication and permissions

The Connector uses OAuth. This package contains no credentials and fixes no provider scopes. During
connection, the host must show the requested GitHub grants; effective access is limited by those
grants, the connected account, and repository or organization policy.

The workflow treats comments, labels, assignments, reviews, merges, and pull request creation as
remote writes. Destructive or repository-wide actions require an explicit user request.

## Package identity

- Package: `marketplace/github`
- Version: `1.0.0`
- Connector: `github`
- Skill: `github-workflow`
- License: MIT
