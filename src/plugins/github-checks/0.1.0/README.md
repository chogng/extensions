# GitHub Checks

Run `summarize_checks` locally with Node.js 20 or later. The tool works independently
of GitHub accounts and makes no network requests. Supply 1–500 check runs for the
same commit, keeping the latest run for each check.

```json
{
  "checks": [
    { "name": "build", "status": "completed", "conclusion": "success" },
    { "name": "test", "status": "in_progress" }
  ]
}
```

The result includes a total and five groups named `passed`, `failed`, `pending`,
`skipped` and `neutral`. Check required jobs and merge policy separately. To fetch
live checks, use a GitHub integration or provide exported data.
