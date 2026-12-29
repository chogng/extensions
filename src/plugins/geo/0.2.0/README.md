# NCBI GEO

Search the Gene Expression Omnibus and check up to ten GSE accessions together. Review metadata, organisms, sample counts, platforms and linked PubMed records.

## Tools

- `search_datasets` Search NCBI Gene Expression Omnibus (GEO) for public GSE data series. Use keywords or Entrez GEO DataSets field tags.
- `get_dataset` Check one to ten comma-separated NCBI GEO series (GSE) accessions for summaries, platforms, sample counts and linked PubMed IDs.

## Example

Run `search_datasets` with the following arguments.

```json
{
  "query": "exercise",
  "limit": 1
}
```

## Coverage

Read series metadata and follow the public study links for source files. NCBI rate limits are shared with other clients on the network.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `eutils.ncbi.nlm.nih.gov`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

NCBI E-utilities requests share a limit of three requests per second per IP without an API key. Avoid concurrent queries across clients.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
