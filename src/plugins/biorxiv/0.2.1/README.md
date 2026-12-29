# bioRxiv and medRxiv

Search bioRxiv and medRxiv through Europe PMC or OpenAlex. Check DOI versions, filter archive records by date or funder, and inspect categories, publication links and usage statistics.

## Tools

- `search_preprints` Search bioRxiv and medRxiv by keyword. Auto uses Europe PMC, with OpenAlex as a fallback after server errors. Use get_preprint to verify versions and publication status.
- `get_preprint` Check a preprint DOI in the source archive. Returns the latest or requested version, its abstract and any linked journal DOI.
- `browse_preprints` Find journal publications, posted preprints or funding acknowledgments in a date range up to 92 days. Dates refer to publication for published and posting for the other views.
- `list_categories` List archive category names and collection links from the bundled public subject directory.
- `archive_statistics` List monthly or annual posting, revision, abstract view, full text view or PDF download counts, newest first.

## Example

Run `search_preprints` with the following arguments.

```json
{
  "query": "walking",
  "archive": "biorxiv",
  "limit": 1
}
```

## Coverage

Keyword search uses Europe PMC and can fall back to OpenAlex on server errors before paging starts. Select an index explicitly for a consistent search. Different indexes can have different coverage and syntax. Archive-specific DOI, date, funder and statistics queries use the preprint servers. Indexing can lag behind a new posting. Treat preprints separately from peer-reviewed versions.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `api.biorxiv.org`, `www.ebi.ac.uk`, `api.medrxiv.org`, `api.openalex.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

Europe PMC relevance scores can change between requests. The cursor tracks up to 20 recent DOI fingerprints locally. Only the original service token is sent to Europe PMC. If an entire page repeats, the plugin tries one additional page. A short or empty page with a cursor can still have more results. Deduplicate the final bibliography by DOI.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
