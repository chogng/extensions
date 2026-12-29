# Structures and Interactions

Check EMDB entries and validation summaries, AlphaFold model coverage, curated complexes and experimental interaction records. Install RCSB PDB for experimental structure entries.

## Tools

- `search_maps` Search the EM Data Bank for microscopy entries, resolutions, release dates and linked PDB structures.
- `map_entries` Look up EMDB metadata by section. Validation summarizes the deposited map analysis and schema checks.
- `search_complexes` Find curated Complex Portal complexes by participant accession, gene or name.
- `get_complexes` Get named complexes, functions and up to 40 annotated participants per complex.
- `search_intact` Look up IntAct interactors, interaction evidence or a network. The network includes only nodes and edges from the requested page, including repeated observations.
- `get_interaction` Get an IntAct interaction, its publication, detection method, confidence and negative evidence flag.
- `predicted_structures` Find AlphaFold DB model metadata and confidence summaries. Supply a residue or range to check whether a model covers the whole interval.

## Example

Run `search_maps` with the following arguments.

```json
{
  "query": "apoferritin",
  "limit": 2
}
```

## Coverage

The IntAct network is limited to the returned page of evidence. A predicted structure is not an experimental observation. Large EMDB analyses may exceed response limits. Use the separate RCSB PDB plugin for experimental structures.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `www.ebi.ac.uk`, `alphafold.ebi.ac.uk`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
