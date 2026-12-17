# Crossref

Use `search_papers` with a public `query` and optional `limit` (1–10, default 5). It covers journal articles, conference papers and posted content. Match the author, title and year before citing. Use `lookup_doi` with a bare DOI or resolver link to check a single record of any type. This replaces the two Science 0.3.0 literature tools. An update can itself be a notice. Check its direction and linked DOI. Missing metadata does not rule out a correction.

## Runtime and data

The packaged stdio tool sends the identifiers or search inputs above to [api.crossref.org](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) over HTTPS. Results are shared with the model. The plugin keeps no local history, requests no workspace permission and needs no account or token. Host and service retention policies apply.

The marketplace runtime uses Python 3.13 with the standard library. Direct launch uses Python 3.9+ on the Unix host PATH. Offline calls cannot reach the database.
