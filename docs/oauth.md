# OAuth 2.0 and API tokens

## Set up the app

Configure both products on one
[Atlassian 3LO app](https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/).
Register the exact callback URI, add the scopes below and enable sharing under
Distribution before distributing the consent link to other users. Everything
the application does on a site happens as the consenting account, so consider
a dedicated account per customer.

## Connect a tenant

1. Generate a random, single-use state bound to the browser session. Redirect
   to `app.authorization_url(redirect_uri, scopes, state)`. The helper includes
   `offline_access`. Verify the returned state in your callback before
   exchanging the code.
2. `app.connect(tenant, code, redirect_uri=...)` exchanges the code, stores the
   rotating pair and returns the sites the grant covers, each once with its
   merged scopes. Let the user choose one and keep its `cloud_id` and `url`.
3. `app.site(tenant, cloud_id, url=url)` returns the client for every later
   request. The URL enables browser links such as `jira.issues.web_url(key)`.

The strategy keeps a valid pair in memory and reads the store only when the
access token is within 60 seconds of expiry or was rejected with a 401.

`ReauthorizationRequired` means the grant is missing, expired after 90 days
without use, or revoked; call `app.forget(tenant)` and ask the user to connect
again. `InsufficientScope` means the grant lacks a scope for the operation.
Atlassian reports that as a 401, which the client does not answer with a
refresh.

`OAuth3LO` and the functions in `atlassify.oauth` remain available for custom
wiring. `oauth.accessible_resources` returns Atlassian's raw list with one
entry per product, `oauth.accessible_sites` the merged one.
`oauth.authorization_url(client_id, redirect_uri=..., scopes=..., state=...)`
builds the consent link without an `OAuthApp`.

## Token stores

Implement three members: async `load(tenant_id) -> Tokens | None`, async
`save(tenant_id, tokens) -> None` and `lock(tenant_id)`, which returns an async
context manager that serializes rotation for that tenant. Store
`Tokens.model_dump_json()` securely and restore with
`Tokens.model_validate_json(...)`. `expires_at` is Unix time in seconds and
`scopes` holds the granted scopes. Use a distinct storage key per grant.

- In one process, inherit `TenantLocks` for `lock`, as `InMemoryTokenStore` does.
- With several workers, return a lock they share, e.g. a Postgres advisory
  lock or a Redis lock. The strategy loads the pair again inside the lock, so
  a worker that waited uses the pair another worker just rotated.

## API tokens

`BasicTokenAuth(email, api_token)` with `Atlassian(site="example", auth=auth)`
addresses the site directly. An
[API token with scopes](https://support.atlassian.com/atlassian-account/docs/manage-api-tokens-for-your-atlassian-account/)
only works through Atlassian's gateway. Pass the site's cloud ID for it:
`BasicTokenAuth(email, api_token, cloud_id="...")`, and keep `site=` for
browser links.

## Scopes by operation

The table uses Jira classic scopes and Confluence granular scopes where
available. Combine rows for composite operations. The consenting account also
needs the relevant project or space permissions.

| Operation | Scopes |
| --- | --- |
| Jira metadata and reads, JQL, projects, comments, transitions, link types, media nodes | `read:jira-work` |
| Issue create or ensure, update by field name, transition by name | `read:jira-work`, `write:jira-work` |
| Plain update, comment, remote link, issue link, attachment | `write:jira-work` |
| `users.myself`, `users.assignable` | `read:jira-user` |
| Space lookup and list | `read:space:confluence` |
| Page get, children, title search | `read:page:confluence` |
| CQL search | `search:confluence` |
| Page create, explicit version update | `write:page:confluence` |
| Automatic version update, upsert by space ID | `read:page:confluence`, `write:page:confluence` |
| Confluence attachment upload | `write:confluence-file` (classic) or `read:content-details:confluence` and `write:attachment:confluence` |
| Refresh tokens | `offline_access` |
