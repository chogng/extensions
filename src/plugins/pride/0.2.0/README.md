# PRIDE

Search PRIDE Archive and check project accessions, published metadata, proteins reported in a project and projects associated with a protein.

## Tools

- `search_datasets` Search the PRIDE Archive for public proteomics datasets by keyword.
- `get_dataset` Look up PRIDE projects by one to three comma-separated PXD or PRD accessions. Returns metadata, dataset DOIs and linked papers.
- `project_proteins` Browse the proteins indexed for a PRIDE project. With a keyword, filter each page of up to 100 proteins and follow next_cursor even on an empty page.
- `projects_for_protein` Find PRIDE datasets for a UniProt accession. Returns evidence tiers and reported peptide counts.

## Example

Run `search_datasets` with the following arguments.

```json
{
  "query": "myoglobin",
  "limit": 1
}
```

## Coverage

Protein evidence varies with project processing and indexing. A project with no indexed protein results may still have downloadable data.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `www.ebi.ac.uk`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
