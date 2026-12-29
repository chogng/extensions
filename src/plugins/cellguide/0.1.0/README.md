# CELLxGENE CellGuide

Browse the current CELLxGENE CellGuide snapshot. Look up cell ontology IDs, tissue annotations, marker genes and the source collections behind an entry.

## Tools

- `search_cell_types` Search human cell types by name, synonym or CL identifier. Exact names and IDs rank first.
- `get_cell_type` Read the Cell Ontology definition, linked human tissues or source collections and publications for a cell type.
- `marker_genes` Find reported marker genes by cell type. Separate curated markers from computed associations and include the reported organism and tissue when available.

## Example

Run `search_cell_types` with the following arguments.

```json
{
  "query": "B cell",
  "limit": 2
}
```

## Coverage

Results refer to a public CellGuide snapshot. Tissue and marker annotations are source-dependent. Inspect the source collections for the selected cell type.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `cellguide.cellxgene.cziscience.com`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
