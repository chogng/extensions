# arXiv

Find preprints by title, author or subject and check up to ten arXiv IDs at once. Compare abstracts and versions, then follow the source and PDF links.

## Tools

- `search_preprints` Search arXiv by keywords or field syntax such as ti:graph AND cat:cs.LG.
- `get_preprint` Look up one to ten comma-separated arXiv IDs with optional versions, e.g. 1706.03762v1.

## Example

Run `search_preprints` with the following arguments.

```json
{
  "query": "graph theory",
  "limit": 1
}
```

## Coverage

Use the sort option to order matches by relevance or submission date. Keep version suffixes when citing a particular preprint. Requests are paced per process.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `export.arxiv.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
