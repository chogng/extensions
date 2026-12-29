# ZINC22

Search CartBlanche22 by ZINC ID, SMILES or supplier code. Follow pending searches and locate 3D archive directories. Structure searches identify results from the separate SmallWorld index.

## Tools

- `get_substances` Look up ZINC22 and legacy ZINC20 IDs, structures, catalog references and the 3D archive directory pattern when a tranche exists. No files are downloaded.
- `search_supplier` Find ZINC compounds by supplier code. Optionally restrict the search to known candidate ZINC IDs and verify their catalog links. A pending search can be resumed by task ID.
- `check_search` Resume a pending CartBlanche22 search or page a finished result using its task_id. Pass the same code for a catalog-restricted search.
- `search_smiles` Search ZINC by SMILES. Auto checks CartBlanche22, then tries the independent all-ZINC SmallWorld index only if ZINC22 has no hits. Results name the actual collection.

## Example

Run `get_substances` with the following arguments.

```json
{
  "ids": "ZINCgs0000000OAi"
}
```

## Coverage

Keep case-sensitive accession characters. A queued CartBlanche22 search can take several minutes. Resume the same task ID with check_search after a delay. Repeat the supplier code for restricted checks. A pending response is not a negative result. The 3D location is a tranche directory pattern. Individual file presence is unverified. Automatic SMILES search tries the separate all-ZINC SmallWorld index after an empty CartBlanche22 search and labels that source.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `cartblanche22.docking.org`, `sw.docking.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
