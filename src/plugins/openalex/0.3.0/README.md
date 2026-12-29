# OpenAlex

Search OpenAlex by topic, DOI or ID. Follow citing papers and references and inspect author and venue records. Public search uses a shared allowance. OpenAlex sign-in is optional.

## Tools

- `search_public_works` Search OpenAlex using the shared public allowance. Prefer the signed-in connector when available.
- `get_public_work` Check a DOI or OpenAlex work ID and list reference IDs using the shared public allowance.
- `find_citing_works` Find works citing this OpenAlex W identifier using the shared public allowance.
- `find_references` Read the works cited by an OpenAlex work, with titles and DOIs. For papers citing it use find_citing_works.
- `find_profiles` Search OpenAlex authors or journals and other publication venues by name. Use an A or S identifier for an exact profile.

## Example

Run `search_public_works` with the following arguments.

```json
{
  "query": "graph theory",
  "limit": 1
}
```

## Coverage

Public search uses the network’s shared allowance. The [official OpenAlex connector](https://help.openalex.org/access/connector/) is optional. Connect through the host to use its account allowance. Never send credentials in tool arguments. Disconnecting leaves public search available.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `api.openalex.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
