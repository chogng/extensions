# OpenAlex

Sign-in is optional. Public lookups send only the public query or identifier to the [OpenAlex API](https://help.openalex.org/api/authentication/). The keyless allowance is shared on the network and may run out. Avoid automatic retries when rate limited.

- `search_public_works` takes a `query` and optional `limit` (1–10, default 5).
- `get_public_work` takes an `identifier` (DOI or OpenAlex W ID) and includes the first 30 reference IDs when available.
- `find_citing_works` takes a `work_id` and optional `limit` to find later papers that cite that work.

Continue a search or citation list by passing `next_cursor` as `cursor` with the original arguments. Stop when no cursor is returned.

Choose **Sign in to OpenAlex** when installation completes or **Not now** to stay signed out. For a local ZIP, enable the plugin and review its requested permissions first. The OpenAlex account is also available later in **Connections** in a desktop build with browser OAuth support. Use the tools advertised by the [official OpenAlex MCP service](https://help.openalex.org/access/connector/) after authorization. OAuth credentials belong in the host. Never send keys in chat. Disconnecting this account leaves the public tools available.

## Runtime and data

Public queries use a packaged Python standard library process (managed Python 3.13). The optional remote service uses Streamable HTTP at `https://mcp.openalex.org/mcp`. Both require a network connection. Queries go to OpenAlex and results are shared with the model. Service and host retention policies apply. The plugin requests no access to workspace files.
