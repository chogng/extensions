# UniProt

Use `search_proteins` with a keyword such as `myoglobin` or a UniProtKB expression such as `gene:MB AND organism_id:9606`. Set `reviewed` to true for Swiss-Prot or false for TrEMBL. Omit the filter to search both.

Use `get_protein` with a primary `accession` such as `P02144`. Follow the PDB IDs with RCSB PDB. The plugin requests names, organism, genes, length and selected cross-references through the [UniProt REST API](https://www.uniprot.org/help/api_queries) on `rest.uniprot.org`. It does not request sequence content. See [UniProt attribution](https://www.uniprot.org/help/license).

## Search and privacy

Pass a public `query` and optional `limit` from 1 to 10 (default 5). To continue, pass `next_cursor` as `cursor` with the same query, filters and limit. Stop on an empty page or when no cursor is returned.

The local MCP server runs in managed Python 3.13. Lookups use HTTPS and require no account or API key. Only search terms, filters, identifiers and pagination parameters are sent to the listed services. Results are shared with the model. The plugin requests no workspace access and stores no history. Host and service retention policies apply. This is an independent integration.
