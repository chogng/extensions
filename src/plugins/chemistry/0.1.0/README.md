# Public Chemistry

Look up compounds, similar structures, assay summaries and reported hazard labels in PubChem. Follow ChEBI ontology links, search Rhea equations and inspect BindingDB measurements.

## Tools

- `search_compounds` Find PubChem compounds by name, InChIKey or 2D similarity to a reference CID. Similarity is capped at the first 100 hits.
- `get_compounds` Get PubChem compound names, formulas, weights, structural identifiers and computed properties.
- `compound_evidence` Read PubChem assay summary rows or reported GHS hazard labels for a CID. Labels are partial and do not replace the current safety data sheet.
- `search_chebi` Find ChEBI entities by name or keyword and obtain their ontology IDs.
- `chebi_record` Get a ChEBI entity definition or browse its incoming and outgoing ontology relations with explicit endpoints.
- `reactions` Search Rhea reaction equations or resolve one reaction accession to curated metadata and references.
- `binding_records` Read BindingDB measurement records for a UniProt target or a compound. Supply exactly one identifier. Results depend on the selected cutoff.

## Example

Run `search_compounds` with the following arguments.

```json
{
  "query": "aspirin",
  "limit": 2
}
```

## Coverage

The safety view only summarizes available GHS label statements and links to the source. Check the current safety data sheet. Similarity results are limited to 100 PubChem hits. BindingDB results depend on the specified cutoff.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `pubchem.ncbi.nlm.nih.gov`, `www.ebi.ac.uk`, `sparql.rhea-db.org`, `bindingdb.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
