# ClinicalTrials.gov

Search ClinicalTrials.gov by condition, sponsor, investigator or eligibility criteria. Look up an NCT number and compare primary and secondary outcomes and time frames.

## Tools

- `search_studies` Search ClinicalTrials.gov for registrations by topic, sponsor, eligibility criteria or investigator name. Status and results availability describe registry records.
- `get_study` Check one ClinicalTrials.gov registration by NCT number, with summary and linked PubMed references. Background references need not report this study's results.
- `study_endpoints` Compare planned primary, secondary and other endpoints to posted outcome measures. Matches use exact normalized titles, not a clinical assessment.

## Example

Run `search_studies` with the following arguments.

```json
{
  "query": "walking",
  "status": "RECRUITING",
  "limit": 1
}
```

## Coverage

The registry describes submitted records. Registration or estimated study dates do not establish results. Review outcome definitions and time frames in each study.

## Data access

The local MCP server runs in managed Python 3.13. Public lookups require no API key. Queries use HTTPS on `clinicaltrials.gov`. Only send public search terms, filters or identifiers. Results are shared with the model. The plugin requests no workspace access and stores no history. Provider and host retention policies apply.

For paged results, pass `next_cursor` as `cursor` with the same filters and limit. Stop when no cursor is returned. Keep requests within each provider’s shared rate limits.

This is an independent integration. Data, logos and linked documents remain subject to their source terms. See [attribution](NOTICE.txt).
