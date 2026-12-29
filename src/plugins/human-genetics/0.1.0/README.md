# Human Genetics

Find GWAS traits, studies, variants and associations. Browse PheWeb phenotype catalogs and compare population summaries from FinnGen and BioBank Japan with their reference builds.

## Tools

- `search_gwas` Search GWAS Catalog traits and studies, or retrieve published associations by rsID, mapped gene or trait. Associations do not imply causality.
- `get_gwas_record` Look up a GWAS study or a catalogued human variant by accession.
- `phenotype_catalog` Omit panel to list supported PheWeb sites and reference builds. Select a panel to browse or search its phenotype names and codes.
- `phenotype_associations` Find population-level PheWeb statistics for a variant or a FinnGen gene, ordered by p-value. FinnGen uses GRCh38, BioBank Japan uses GRCh37.

## Example

Run `search_gwas` with the following arguments.

```json
{
  "view": "traits",
  "query": "height",
  "limit": 2
}
```

## Coverage

FinnGen R12 uses GRCh38. BioBank Japan PheWeb uses GRCh37. Do not reuse a position across assemblies without a verified mapping. Cohort associations alone do not establish causality.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `www.ebi.ac.uk`, `r12.finngen.fi`, `pheweb.jp`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
