# Protein Annotation

Find protein domains, families, clans and proteomes. Inspect tissue annotations and map STRING identifiers, associations and similarity scores.

## Tools

- `search_families` Search InterPro entries, Pfam families or Pfam clans by keyword. For exact IDs use get_family.
- `get_family` Resolve an InterPro or Pfam ID. Clan records include a sample of member families and their total count.
- `family_membership` List domain annotations along a UniProt entry, or browse reviewed proteins and proteomes containing a Pfam family.
- `search_atlas` Search the Human Protein Atlas by gene or protein name and obtain Ensembl IDs for atlas_gene.
- `atlas_gene` Look up a Human Protein Atlas gene profile and its reported tissue and cellular annotations.
- `protein_network` Map symbols in STRING, retrieve functional association edges or compare homology scores and best matches. Scores for associations do not imply direct physical binding.

## Example

Run `search_families` with the following arguments.

```json
{
  "database": "interpro",
  "query": "globin",
  "limit": 2
}
```

## Coverage

InterPro provides domain and Pfam annotations. The Human Protein Atlas reports gene and tissue annotations. STRING v12.0 associations do not imply direct binding.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `www.ebi.ac.uk`, `www.proteinatlas.org`, `version-12-0.string-db.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
