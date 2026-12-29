# Omics Archives

Inspect ArrayExpress experiments, files and samples in BioStudies. Browse MetaboLights public studies and files and find MGnify analyses. GEO and PRIDE are available separately.

## Tools

- `search_experiments` Find public ArrayExpress experiments in BioStudies. Use the accession to inspect an experiment, file list or sample table.
- `get_experiment` Read experiment metadata, file entries or distinct sample labels with selected public characteristics from the SDRF.
- `list_metabolights` List published MetaboLights study accessions for use with get_metabolights or metabolights_files.
- `get_metabolights` Get descriptions, release status and organisms for public metabolomics studies.
- `metabolights_files` List study metadata files or search the public data file index for an individual MetaboLights study.
- `search_mgnify` Search public MGnify metagenomics study titles and summaries.
- `get_mgnify` Read MGnify study records or page through published analysis accessions, dates and status for one study.

## Example

Run `search_experiments` with the following arguments.

```json
{
  "query": "exercise",
  "limit": 2
}
```

## Coverage

The samples view reads selected columns from a public SDRF table over HTTPS. A file-index fallback reports only linked labels and identifies the limitation. Install NCBI GEO or PRIDE for their separate archives.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `www.ebi.ac.uk`, `ftp.ebi.ac.uk`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
