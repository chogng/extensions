# Unpaywall

Use `find_open_access` with `doi` and an `email` explicitly supplied for Unpaywall. Both are sent to the service. The address is visible to the model and may appear in host tool history. Never infer an address or submit someone else's. Without approval, use another source.

The result lists up to ten distinct open locations, best first, with available PDF URLs, versions and licenses. A closed status only means this lookup found no open copy. The tool does not download any file.

## Runtime and data

The packaged stdio tool sends the identifiers or search inputs above to [api.unpaywall.org](https://unpaywall.org/api/v2) over HTTPS. Results are shared with the model. The plugin keeps no local history, requests no workspace permission and needs no account or token. Host and service retention policies apply.

The marketplace runtime uses Python 3.13 with the standard library. Direct launch uses Python 3.9+ on the Unix host PATH. Offline calls cannot reach the database.
