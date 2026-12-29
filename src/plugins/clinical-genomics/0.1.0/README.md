# Clinical Genomics

Compare ClinGen curations with CIViC variants, evidence items and assertions. Explore Open Targets disease associations and drug candidates. Check review status and dates before drawing conclusions.

## Tools

- `clingen_gene` Retrieve ClinGen gene-disease validity, dosage assertions or adult and pediatric actionability report metadata. Use the date and linked report to check currency. Not medical advice.
- `clingen_classifications` List released ClinGen Evidence Repository classifications with conditions, panel attribution and dates. Preserve differing panel interpretations.
- `search_civic` Search CIViC genes, variants, molecular profiles, diseases, therapies, evidence and assertions. Use gene_id for variants or profiles, variant_id for evidence or assertions. Review status and flags before interpretation.
- `civic_record` Read an individual CIViC variant, evidence item, assertion or molecular profile by its numeric ID.
- `open_targets` Query Open Targets through named GraphQL lookups. Search for IDs, read drug or target metadata or explore disease associations and drug candidates. Development stages include investigational uses.
- `open_targets_query` Read additional public fields from the Open Targets Platform GraphQL API. Prefer open_targets for common tasks. Provide a named query and a small selection of fields, with public identifiers only.

## Example

Run `clingen_gene` with the following arguments.

```json
{
  "view": "validity",
  "gene": "BRCA1",
  "limit": 2
}
```

## Coverage

These are research records. Check assertion status, date and context. Drug candidates may be investigational. For additional fields in the [Open Targets schema](https://platform-docs.opentargets.org/data-access/graphql-api), use a named read operation in `open_targets_query`. Pass a JSON object string in `variables_json`. Include public identifiers only. Partial GraphQL responses are rejected.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `search.clinicalgenome.org`, `actionability.clinicalgenome.org`, `erepo.genome.network`, `civicdb.org`, `api.platform.opentargets.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

The runtime installs the pinned certifi package to supplement trusted certificate roots. HTTPS certificate checks remain enabled.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
