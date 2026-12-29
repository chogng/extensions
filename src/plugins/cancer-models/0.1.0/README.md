# cBioPortal

Find public cBioPortal cohorts, profiles and clinical attribute definitions. Summarize mutation events, observed frequencies and copy numbers for one gene without returning patient identifiers.

## Tools

- `list_studies` Browse public cancer studies by ID, title or cancer type. Sample counts are study totals.
- `get_study` Inspect a study, molecular profiles or definitions of available clinical attributes. Returns no participant records.
- `gene_alterations` Summarize recurring mutations, observed mutation frequency or discrete copy numbers for a gene. Frequencies use the study's profiled sample list, which can include samples without coverage of this gene.

## Example

Run `list_studies` with the following arguments.

```json
{
  "query": "brca_tcga",
  "limit": 2
}
```

## Coverage

Frequency is the number of distinct samples with a recorded mutation divided by the size of the profiled sample list. Individual gene coverage can differ. The tool requires an unambiguous profile and cohort. It returns aggregated counts without sample or patient identifiers.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `www.cbioportal.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
