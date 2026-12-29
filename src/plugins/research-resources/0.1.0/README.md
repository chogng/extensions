# Research Resources

Search Grants.gov by topic, agency and status. Look up Antibody Registry entries by name, catalog number or RRID and inspect public registry statistics.

## Tools

- `search_grants` Find US Grants.gov opportunities by keyword and agency. Default status is posted. Dates are the values reported by the agency.
- `search_antibodies` Search Antibody Registry records by keyword or exact catalog number. Catalog mode checks identifiers in the first 100 public text matches.
- `get_antibody` Resolve an antibody RRID to its registry record. Check the vendor and catalog number before citing it.
- `registry_statistics` Return the size and last update date reported by the Antibody Registry.

## Example

Run `search_grants` with the following arguments.

```json
{
  "query": "education",
  "limit": 1
}
```

## Coverage

Check the current funding notice and verify each catalog number and RRID with its registry. These tools cannot submit applications or order products.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `api.grants.gov`, `www.antibodyregistry.org`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
