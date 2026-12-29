# Rfam RNA

Browse Rfam families, seed membership, model metadata, trees, regions and PDB mappings. Check existing annotations by RNAcentral ID or exact indexed sequence.

## Tools

- `search_families` Search Rfam by keyword for non-coding RNA families and their seed and full member counts.
- `family_record` Resolve either a family accession or mnemonic to both identifiers, descriptions, release and clan metadata.
- `family_archive` Inspect an Rfam archive. Get seed membership, covariance model metadata, tree statistics, mapped sequence regions or PDB cross-references. Each view links to the original file. For seed, model and tree, output=source pages through the archive text in 3,000-character chunks.
- `search_sequence` Find existing Rfam annotations via RNAcentral by URS ID or exact indexed sequence. Only the catalog checksum is sent for a sequence. This does not run a new alignment or find approximate matches.

## Example

Run `search_families` with the following arguments.

```json
{
  "query": "5S_rRNA",
  "limit": 2
}
```

## Coverage

The archive views provide membership, metadata and original file links. For the seed, model or tree, set `output` to `source` for the original text in ordered chunks. No local file permission is required. Exact sequence lookup sends the canonical catalog checksum to RNAcentral and verifies the returned sequence locally. Only existing Rfam annotations are returned. There is no new alignment job. Use only public records.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `rfam.org`, `rnacentral.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
