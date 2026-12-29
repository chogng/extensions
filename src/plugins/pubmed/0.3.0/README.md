# PubMed

Search PubMed by topic or citation. Resolve PMIDs, PMC IDs and DOIs, find related articles and check reuse terms before reading available open text from PubMed Central.

## Tools

- `search_articles` Search PubMed by topic or PubMed field syntax. Returns PMIDs and abstracts when available.
- `get_article` Retrieve a PubMed record by PMID, including abstract and available DOI and PMC link.
- `match_citation` Find candidate PMIDs by a free-text citation with NCBI's citation matcher. Check each candidate against the supplied citation.
- `resolve_article` Convert PMID, PMCID and DOI and check reported access and license information. Auto uses Europe PMC with NCBI as a fallback after server errors. Missing rights information grants no reuse rights.
- `related_articles` Find related PubMed records in the order returned by NCBI ELink, including abstracts.
- `read_open_article` Read a page of open-access full text from NCBI BioC with the source license. The cursor counts characters in the extracted text, excluding figures and references.

## Example

Run `search_articles` with the following arguments.

```json
{
  "query": "walking[Title]",
  "limit": 1
}
```

## Coverage

Identifier lookup uses Europe PMC and can fall back to NCBI PubMed and [PMC OAI-PMH](https://pmc.ncbi.nlm.nih.gov/tools/oai/) on server errors. Select an index explicitly to restrict the lookup. Check access and license metadata before reuse. The BioC tool reads available open-access passages, omitting figures and references. Abstracts can be copyrighted. See [NCBI policies](https://www.ncbi.nlm.nih.gov/home/about/policies/).

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `eutils.ncbi.nlm.nih.gov`, `pubmed.ncbi.nlm.nih.gov`, `www.ebi.ac.uk`, `www.ncbi.nlm.nih.gov`, `pmc.ncbi.nlm.nih.gov`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

NCBI E-utilities requests share a limit of three requests per second per IP without an API key. Avoid concurrent queries across clients.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
