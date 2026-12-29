# arXiv

Use `search_preprints` with a public `query` such as `ti:transformer AND cat:cs.LG`. The optional `sort` accepts `relevance` (default) or `submittedDate`. The optional `limit` is 1–10 (default 5). Use `get_preprint` with `arxiv_id` such as `1706.03762v1` to check a particular version. The tool returns abstract and PDF links without fetching files. Preprints may differ from published articles.

The server spaces requests by at least three seconds. Use one client at a time across machines to observe [arXiv’s aggregate limits](https://info.arxiv.org/help/api/tou.html).

To continue a search, pass `next_cursor` as `cursor` with the same query, filters and limit. Stop if the result omits it.

## Runtime and data

The packaged stdio tool sends the identifiers or search inputs above to [export.arxiv.org](https://info.arxiv.org/help/api/user-manual.html) over HTTPS. Results are shared with the model. The plugin keeps no local history, requests no workspace permission and needs no account or token. Host and service retention policies apply.

The marketplace runtime uses Python 3.13 with the standard library. Offline calls cannot reach the database.

## Acknowledgement

Thank you to arXiv for use of its open access interoperability. This independent integration has received no review or approval from arXiv and does not speak for arXiv. The logomark identifies the source of the preprint data.
