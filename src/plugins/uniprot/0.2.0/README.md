# UniProt

Find UniProtKB entries by name, gene or organism and compare annotations, functions and PDB links for up to ten accessions at once.

## Tools

- `search_proteins` Search UniProtKB by protein, gene, organism or UniProt query. Results include accession numbers and review status.
- `get_protein` Look up annotations and PDB links for one to ten comma-separated UniProt accessions.

## Example

Run `search_proteins` with the following arguments.

```json
{
  "query": "myoglobin",
  "reviewed": true,
  "limit": 1
}
```

## Coverage

Review entry status, annotation evidence and cross-references before comparing records. Isoform identifiers can have distinct records.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `rest.uniprot.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
