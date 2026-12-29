# PRIDE

Use `search_datasets` with a public keyword such as `myoglobin`. Use `get_dataset` with a project `accession` such as `PXD000001`. The result separates the dataset DOI from the related publications. Check the project link and license before using the data.

Queries go to the [PRIDE Archive API](https://www.ebi.ac.uk/pride/ws/archive/v3/webjars/swagger-ui/index.html) on `www.ebi.ac.uk`. The tool selects public project metadata and omits submitter contacts, processing protocols and raw files.

## Search and privacy

Pass a public `query` and optional `limit` from 1 to 10 (default 5). To continue, pass `next_cursor` as `cursor` with the same query, filters and limit. Stop on an empty page or when no cursor is returned.

The local MCP server runs in managed Python 3.13. Lookups use HTTPS and require no account or API key. Only search terms, filters, identifiers and pagination parameters are sent to the listed services. Results are shared with the model. The plugin requests no workspace access and stores no history. Host and service retention policies apply. This is an independent integration.
