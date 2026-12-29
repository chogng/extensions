# ChEMBL

Search ChEMBL by name or identifier. Check compound properties, recorded mechanisms, activities and ADMET measurements with links to the underlying records.

## Tools

- `search_compounds` Search public ChEMBL molecule records by name or synonym and get ChEMBL IDs.
- `get_compound` Look up one ChEMBL molecule by its CHEMBL identifier, including synonyms and reported properties and recorded development phase. Phase alone does not establish a current approval.
- `search_drugs` Search ChEMBL drug names. Report recorded phases, routes and withdrawal flags, not clinical advice.
- `search_targets` Search ChEMBL targets by name. Returns identifiers, type and organism for each record.
- `get_compound_evidence` Read assay measurements, mechanism annotations or reported ADMET assay results. ADMET is assay type A. Values are observations, not predictions or dosing guidance.

## Example

Run `search_compounds` with the following arguments.

```json
{
  "query": "aspirin",
  "limit": 1
}
```

## Coverage

Keep measurement units, relation qualifiers and assay types when comparing results. An absent record does not establish inactivity or safety.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `www.ebi.ac.uk`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
