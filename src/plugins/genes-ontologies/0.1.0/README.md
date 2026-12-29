# Genes and Ontologies

Find gene annotations with MyGene.info, browse OLS ontologies, check QuickGO annotations and map proteins to Reactome pathways. Install UniProt for full protein records.

## Tools

- `search_genes` Find gene symbols, aliases, Entrez IDs, Ensembl IDs and annotation summaries in MyGene.info.
- `ontology_terms` Browse the OLS ontology catalog, search term labels or look up an exact OBO identifier such as GO:0008150. For terms in another ontology supply its short name.
- `protein_links` Map a UniProt accession to QuickGO annotations and evidence codes or Reactome pathways and stable IDs.

## Example

Run `search_genes` with the following arguments.

```json
{
  "query": "symbol:MB",
  "limit": 1
}
```

## Coverage

Use the returned ontology identifiers when following links between services. For detailed UniProt records, install the UniProt extension.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `mygene.info`, `www.ebi.ac.uk`, `reactome.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
