# Gene Regulation

Explore JASPAR collections, taxa, releases, matrix records and version history. Search UniBind datasets and inspect their public annotations.

## Tools

- `browse_jaspar` Browse JASPAR matrix records, species, taxonomic groups, collections or release notes. Text and group filters apply to matrices.
- `matrix_record` List versions for a JASPAR base identifier or retrieve the annotations and published frequency table for an exact version.
- `search_binding_datasets` Search UniBind transcription-factor binding site datasets and report peak counts, IDs and original links.
- `get_binding_dataset` Read UniBind dataset metadata, linked JASPAR entries and summary statistics for each binding-site collection.

## Example

Run `browse_jaspar` with the following arguments.

```json
{
  "view": "matrices",
  "limit": 1,
  "query": "CTCF"
}
```

## Coverage

Record JASPAR release and matrix version when citing a record. UniBind results describe public binding datasets.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `jaspar.elixir.no`, `unibind.uio.no`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
