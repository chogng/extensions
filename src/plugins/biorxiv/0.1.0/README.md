# bioRxiv and medRxiv

Use `search_preprints` with a topic such as `walking`. Set `archive` to `biorxiv` or `medrxiv` to narrow the search. The search uses [Europe PMC](https://europepmc.org/RestfulWebService) on `www.ebi.ac.uk`. Its index may lag behind new or revised postings.

Use `get_preprint` with a bare `doi` or DOI resolver URL to check the [source archive](https://api.biorxiv.org/). Set `archive` when known. Otherwise the tool checks bioRxiv first and medRxiv if necessary, both through `api.biorxiv.org`. The default is the latest available version. Set `version` to a positive integer to check a specific posting. Verify any linked journal DOI independently. Preprints may change or be withdrawn.

## Search and privacy

Pass a public `query` and optional `limit` from 1 to 10 (default 5). To continue, pass `next_cursor` as `cursor` with the same query, filters and limit. Stop on an empty page or when no cursor is returned.

The local MCP server runs in managed Python 3.13. Lookups use HTTPS and require no account or API key. Only search terms, filters, identifiers and pagination parameters are sent to the listed services. Results are shared with the model. The plugin requests no workspace access and stores no history. Host and service retention policies apply. This is an independent integration.
