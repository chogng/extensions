# ClinicalTrials.gov

Use `search_studies` with a topic such as `walking` and optional `status` such as `RECRUITING`. Use `get_study` with an `nct_id` such as `NCT01234567`. The tool requests selected fields through the [ClinicalTrials.gov API](https://clinicaltrials.gov/data-api/api) at `clinicaltrials.gov`. It omits personal contacts and individual participant data.

Check the record's last update date and whether dates and enrollment are estimates or actual observations. A registration or a posted results flag cannot establish a treatment effect. Background papers can describe other studies. Open the linked registry record for context. See the [terms of use](https://clinicaltrials.gov/about-site/terms-conditions).

## Search and privacy

Pass a public `query` and optional `limit` from 1 to 10 (default 5). To continue, pass `next_cursor` as `cursor` with the same query, filters and limit. Stop on an empty page or when no cursor is returned.

The local MCP server runs in managed Python 3.13. Lookups use HTTPS and require no account or API key. Only search terms, filters, identifiers and pagination parameters are sent to the listed services. Results are shared with the model. The plugin requests no workspace access and stores no history. Host and service retention policies apply. This is an independent integration.
