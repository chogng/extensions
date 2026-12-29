# RCSB PDB

Use `search_structures` with a public keyword such as `myoglobin`. Use `get_structure` with a `pdb_id` such as `4HHB` or `pdb_00004hhb`. Both return entry metadata and available primary publication identifiers. Entries may have no associated paper or resolution. The plugin does not fetch coordinates.

Keywords go to the [RCSB Search API](https://search.rcsb.org/) on `search.rcsb.org`. The tool sends the resulting entry IDs to the [RCSB Data API](https://data.rcsb.org/) on `data.rcsb.org` in one batch. Direct ID lookups use only the Data API. See [RCSB PDB usage and attribution](https://www.rcsb.org/pages/usage-policy).

The managed runtime installs [certifi 2026.11.20](https://pypi.org/project/certifi/2026.11.20/) from its pinned PyPI wheel on first use if uncached. The host verifies its SHA-256 digest. This supplies current certificate roots for Python installations that lack them. TLS verification remains enabled.

## Search and privacy

Pass a public `query` and optional `limit` from 1 to 10 (default 5). To continue, pass `next_cursor` as `cursor` with the same query, filters and limit. Stop on an empty page or when no cursor is returned.

The local MCP server runs in managed Python 3.13. Lookups use HTTPS and require no account or API key. Only search terms, filters, identifiers and pagination parameters are sent to the listed services. Results are shared with the model. The plugin requests no workspace access and stores no history. Host and service retention policies apply. This is an independent integration.
