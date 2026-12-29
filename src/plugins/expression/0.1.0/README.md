# GTEx Expression

Explore GTEx tissue, dataset and sample metadata. Resolve gene IDs, compare expression, find highly expressed genes and inspect eQTL results. Each result identifies its dataset.

## Tools

- `browse_catalog` Read GTEx release information, tissue identifiers or public sample metadata. Sample results omit subject IDs and pathology notes.
- `resolve_genes` Resolve a symbol or gene ID to the correct GENCODE version for the selected GTEx release.
- `tissue_expression` Find tissue medians, summary statistics, anonymous expression values for one gene and tissue, or the top expressed genes in a tissue. Values page across observations.
- `expression_associations` Look up eGenes, single-tissue associations, v8 multi-tissue meta-analysis or a single GTEx dynamic eQTL calculation. Returns summary statistics only.

## Example

Run `browse_catalog` with the following arguments.

```json
{
  "view": "dataset"
}
```

## Coverage

The default GTEx dataset is v10. The multi-tissue association view uses the published v8 data. Check release and tissue before comparing values. Results are research summaries.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `gtexportal.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
