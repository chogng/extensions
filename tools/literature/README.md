# Research database plugins

Install only the sources you need. The [Literature Review skill](../../src/skills/literature-review/0.2.0/skills/literature-review/SKILL.md) guides source selection, checks identifiers and helps avoid counting a preprint and its published article twice. It grants no network access.

Each plugin runs a small MCP server locally using the host's managed Python runtime. It sends the search or identifier to the public HTTPS services below. The plugins need no API keys. Upstream rate limits apply.

| Source | What to look up | API hosts |
| --- | --- | --- |
| arXiv | Preprints by topic or arXiv ID | `export.arxiv.org` |
| bioRxiv and medRxiv | Preprints in Europe PMC and versions by DOI in the source archive | `www.ebi.ac.uk`, `api.biorxiv.org` |
| Crossref | Citations by topic or DOI | `api.crossref.org` |
| OpenAlex | Papers, references and citing papers | `api.openalex.org` |
| PubMed | Biomedical literature by topic or PMID | `eutils.ncbi.nlm.nih.gov` |
| Unpaywall | Open copies by DOI | `api.unpaywall.org` |
| ClinicalTrials.gov | Registered studies by topic or NCT number | `clinicaltrials.gov` |
| NCBI GEO | Gene expression datasets by topic or GSE accession | `eutils.ncbi.nlm.nih.gov` |
| PRIDE | Proteomics datasets by topic or PXD accession | `www.ebi.ac.uk` |
| ChEMBL | Compound records by name or ChEMBL ID | `www.ebi.ac.uk` |
| RCSB PDB | Structure records by topic or PDB ID | `search.rcsb.org`, `data.rcsb.org` |
| UniProt | Protein records by name or accession | `rest.uniprot.org` |

- [OpenAlex](https://help.openalex.org/api/authentication/) shares its public allowance across a network. Its optional sign-in uses the [official OpenAlex MCP server](https://mcp.openalex.org/mcp). If a rate limit is reached, wait for the allowance to reset or sign in.
- [Unpaywall](https://unpaywall.org/api/v2) requires an email address with each DOI. Use only an address supplied for this purpose. It appears in the tool arguments and is sent to Unpaywall.
- If tools load but report a blocked HTTPS connection, check the plugin's network permissions and DNS answers for the relevant hosts. Some VPNs return synthetic addresses in `198.18.0.0/15`. Ash rejects these before contacting the service. Use a network that returns public addresses for the affected hosts.

## Maintaining the shared adapter

The packages are self-contained. Each includes a snapshot of `literature_mcp.py` for request validation, HTTPS and MCP transport. Provider-specific parsing and tests stay with each integration.

For adapter changes, first create new release directories and update `RELEASES` in `sync.py` to point to them. Run `python3 tools/literature/sync.py` before committing. It refuses to overwrite a committed release. From the repository root, check the snapshots and run the offline tests for each affected plugin.

```sh
python3 tools/literature/sync.py --check
python3 tests/run_plugin.py pubmed
```
