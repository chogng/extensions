# Genetic Variants

Look up allele counts, gene constraint and published coordinate mappings. Explore regional, structural and mitochondrial variants and cross-check ClinVar and dbSNP records.

## Tools

- `search_variants` Resolve an rsID or variant ID prefix to matching gnomAD v4 variant IDs, which can represent different alleles.
- `get_variant` Look up a single gnomAD variant, including allele counts and denominators. For an rsID resolve the allele first.
- `variants_in_locus` Page through gnomAD small, structural or mitochondrial variants, or its ClinVar snapshot, for exactly one gene or GRCh38 interval. Use short intervals for large genes.
- `gene_constraint` Read published gene-level constraint estimates with observed, expected and confidence interval values.
- `liftover_variant` Find published gnomAD mappings between GRCh37 source and GRCh38 liftover coordinates. Specify the input build.
- `search_ncbi_variants` Search ClinVar by keyword or rsID, or dbSNP by human GRCh38 region. Results reflect submitted database records and are not clinical advice.
- `get_ncbi_variants` Fetch ClinVar variation summaries by numeric ID or dbSNP summaries by rsID, preserving requested order.

## Example

Run `search_variants` with the following arguments.

```json
{
  "query": "rs334",
  "limit": 2
}
```

## Coverage

Most gnomAD views use v4 and GRCh38. The mapping view labels both assemblies. ClinVar via gnomAD is a snapshot. Use the NCBI view for current submitted classifications and review status.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `gnomad.broadinstitute.org`, `eutils.ncbi.nlm.nih.gov`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

NCBI E-utilities requests share a limit of three requests per second per IP without an API key. Avoid concurrent queries across clients.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
