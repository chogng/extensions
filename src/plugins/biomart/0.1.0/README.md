# Ensembl BioMart

Browse BioMart databases, datasets, attributes and filters. Select columns and look up annotations or map identifiers using Ensembl’s June 2026 archive.

## Tools

- `browse_catalog` Explore Ensembl marts, datasets, standard or all attributes and filters. Use the returned machine names in query_annotations.
- `query_annotations` Retrieve annotations or translate single and batch identifiers in a filtered TSV query. Use annotation columns, not sequence downloads.

## Example

Run `browse_catalog` with the following arguments.

```json
{
  "view": "marts",
  "limit": 2
}
```

## Coverage

The June 2026 Ensembl archive provides the BioMart service. This is a fixed snapshot. Browse attributes and filters for the chosen dataset before combining them. Column and filter names must be identifiers.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `jun2026.archive.ensembl.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
