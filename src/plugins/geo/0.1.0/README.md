# NCBI GEO

Use `search_datasets` with a public topic such as `exercise` or a GEO DataSets query. Results are restricted to Gene Expression Omnibus series. Use `get_dataset` with a series `accession` such as `GSE100`. Follow the series URL for the source files or use the linked PMIDs in PubMed. The plugin returns series metadata and omits individual sample records.

[NCBI E-utilities](https://www.ncbi.nlm.nih.gov/books/NBK25499/) at `eutils.ncbi.nlm.nih.gov` resolve queries and accessions with ESearch, then retrieve a page with one ESummary call. Requests are spaced within each process. Observe NCBI's shared limit of three requests per second per IP across all clients, including PubMed. Reduce the limit for large series. See [GEO data use](https://www.ncbi.nlm.nih.gov/geo/info/disclaimer.html).

## Search and privacy

Pass a public `query` and optional `limit` from 1 to 10 (default 5). To continue, pass `next_cursor` as `cursor` with the same query, filters and limit. Stop on an empty page or when no cursor is returned.

The local MCP server runs in managed Python 3.13. Lookups use HTTPS and require no account or API key. Only search terms, filters, identifiers and pagination parameters are sent to the listed services. Results are shared with the model. The plugin requests no workspace access and stores no history. Host and service retention policies apply. This is an independent integration.
