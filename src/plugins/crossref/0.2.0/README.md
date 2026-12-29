# Crossref

Use `search_papers` with a public `query` and optional `limit` (1–10, default 5). It covers journal articles, conference papers and posted content. Match the author, title and year before citing. Use `lookup_doi` with a bare DOI or resolver link to check a single record of any type. This replaces the two Science 0.3.0 literature tools. An update can itself be a notice. Check its direction and linked DOI. Missing metadata does not rule out a correction.

To continue a search, pass `next_cursor` as `cursor` with the same query, filters and limit. Stop if the result omits it. Crossref can reorder results as relevance scores change. The cursor remembers fingerprints for the last 20 distinct DOIs, so a page with overlaps may have fewer results than requested. Deduplicate the final list by DOI.

## Runtime and data

The packaged stdio tool sends the identifiers or search inputs above to [api.crossref.org](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) over HTTPS. Results are shared with the model. The plugin keeps no local history, requests no workspace permission and needs no account or token. Host and service retention policies apply.

The marketplace runtime uses Python 3.13 with the standard library. Offline calls cannot reach the database.
