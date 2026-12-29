# Drugs@FDA and Labels

Search openFDA for Drugs@FDA applications, labeled products and pharmacologic classes. Compare matching ingredients and regulatory counts. Confirm details in the source records.

## Tools

- `search_applications` Search openFDA for Drugs@FDA applications by ingredient, brand, sponsor or class. For generic candidates, filter by ingredient and generic_only. Compare form, strength and FDA equivalence codes before drawing conclusions.
- `get_application` Use openFDA to retrieve Drugs@FDA application details, reported products and recent submission statuses by NDA, ANDA or BLA number.
- `application_counts` Count matching Drugs@FDA applications in openFDA or summarize forms, routes, brands, manufacturers, pharmacologic classes and submission dates. One application may contribute to several groups.
- `search_labels` Search openFDA for drug labels by generic name, brand or application. Return a bounded excerpt and the full official label link. For research only.

## Example

Run `search_applications` with the following arguments.

```json
{
  "query": "aspirin",
  "limit": 1
}
```

## Coverage

This independent integration uses public openFDA data. It has no FDA endorsement. A matching ingredient does not establish therapeutic equivalence or interchangeability. Do not rely on these summaries for medical decisions.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `api.fda.gov`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
