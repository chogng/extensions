# ChEMBL

Use `search_compounds` with a public name such as `aspirin`. Use `get_compound` with a `chembl_id` such as `CHEMBL25` to check preferred names, synonyms, type and recorded phase. Some entries have no preferred name, in which case the identifier is displayed. Check the source record for context. The reported phase does not establish current approval or treatment suitability.

The plugin requests selected molecule metadata from [ChEMBL Data Web Services](https://chembl.gitbook.io/chembl-interface-documentation/web-services/chembl-data-web-services) on `www.ebi.ac.uk`. Data are provided by [ChEMBL](https://www.ebi.ac.uk/chembl/) at EMBL-EBI under its [data terms](https://www.ebi.ac.uk/chembl/faq).

## Search and privacy

Pass a public `query` and optional `limit` from 1 to 10 (default 5). To continue, pass `next_cursor` as `cursor` with the same query, filters and limit. Stop on an empty page or when no cursor is returned.

The local MCP server runs in managed Python 3.13. Lookups use HTTPS and require no account or API key. Only search terms, filters, identifiers and pagination parameters are sent to the listed services. Results are shared with the model. The plugin requests no workspace access and stores no history. Host and service retention policies apply. This is an independent integration.
