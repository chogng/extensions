# Ensembl Genomes

Find Ensembl identifiers, cross-references and homologues. Read reference annotations, inspect short sequence windows and look up reported variant consequences through Ensembl REST.

## Tools

- `gene_annotation` Look up a human gene, its database cross-references or homolog identifiers in Ensembl. Homology results contain no alignments.
- `variant_consequences` Read Ensembl VEP annotations for a known human rsID. Predicted transcript consequences do not establish clinical significance.
- `region_features` Find annotated genes, transcripts, exons or known variants overlapping a human reference interval.
- `reference_sequence` Read a bounded page of a published human Ensembl reference sequence by stable ID. Use a transcript for cDNA or CDS. Offsets are zero-based within the returned reference.

## Example

Run `gene_annotation` with the following arguments.

```json
{
  "gene": "MB",
  "view": "gene"
}
```

## Coverage

Specify the species and coordinate system required by the view. Reference sequence requests are bounded. A predicted consequence is not a clinical classification.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `rest.ensembl.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
