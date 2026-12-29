# RCSB PDB

Search the Protein Data Bank for experimental structures. Inspect structure metadata, polymer entities, ligands, resolution and links to published papers.

## Tools

- `search_structures` Search the RCSB Protein Data Bank by keyword. Returns PDB IDs, titles, experimental metadata and available publication links.
- `get_structure` Look up metadata and the primary paper for up to ten comma-separated PDB IDs.
- `list_components` Look up polymer entities or nonpolymer components (including ligands) of an experimental structure.

## Example

Run `search_structures` with the following arguments.

```json
{
  "query": "hemoglobin",
  "limit": 1
}
```

## Coverage

Search by topic or structure identifier. Compare the reported method and resolution, check the polymer or ligand identifiers and follow the publication link.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `search.rcsb.org`, `data.rcsb.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

The runtime installs the pinned certifi package to supplement trusted certificate roots. HTTPS certificate checks remain enabled.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
