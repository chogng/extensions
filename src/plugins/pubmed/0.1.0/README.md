# PubMed

Use `search_articles` with a public PubMed `query` such as `sleep duration[Title]`. The optional `limit` is 1–10 (default 5). ESearch finds PMIDs and EFetch retrieves them in one batch. Use `get_article` with a numeric string `pmid` for a single record. Missing records appear under `missing_pmids`. Check publication types and abstract availability before summarizing findings. PMC links are not downloaded.

The server spaces calls to stay below three requests per second. Avoid concurrent clients that together exceed the NCBI limit per IP. Abstracts may be copyrighted. See [NCBI policies](https://www.ncbi.nlm.nih.gov/home/about/policies/).

## Runtime and data

The packaged stdio tool sends the identifiers or search inputs above to [eutils.ncbi.nlm.nih.gov](https://www.ncbi.nlm.nih.gov/sites/books/NBK25499/) over HTTPS. Results are shared with the model. The plugin keeps no local history, requests no workspace permission and needs no account or token. Host and service retention policies apply.

The marketplace runtime uses Python 3.13 with the standard library. Direct launch uses Python 3.9+ on the Unix host PATH. Offline calls cannot reach the database.
