# atlassify

Build Jira Cloud issues and Confluence Cloud reports from Python 3.12+.
Both async clients share a connection pool, typed Pydantic models and an
[Atlassian Document Format (ADF) builder](https://developer.atlassian.com/cloud/jira/platform/apis/document/structure/).

Install from the checkout with `uv add /path/to/atlassify`. For development, run
`uv sync --locked --all-extras` in this repository.

## Export a finding

Set `ATLASSIFY_SITE` to the site slug (for example, `example` for
`example.atlassian.net`), `ATLASSIFY_EMAIL` to the account email and
`ATLASSIFY_API_TOKEN` to its API token. Change the project, issue type,
custom field and space to ones configured on your site.

```python
import asyncio
import os

from atlassify import Atlassian, BasicTokenAuth
from atlassify.adf import b, doc, h, link, p, panel, status, ul
from atlassify.jira import Dedupe, IssueCreate


async def export() -> None:
    auth = BasicTokenAuth(os.environ["ATLASSIFY_EMAIL"], os.environ["ATLASSIFY_API_TOKEN"])
    url = "https://example.org/reports/checkout"
    body = doc(
        panel("warning", p(b("3 of 5 users"), " missed the coupon field.")),
        h(2, "Steps"),
        ul("Open the cart", "Check out", "Look for the coupon field"),
        p(status("New", color="blue"), " ", link("View report", url)),
    )
    async with Atlassian(site=os.environ["ATLASSIFY_SITE"], auth=auth) as atl:
        result = await atl.jira.issues.ensure(
            IssueCreate(
                project="SHOP",
                issue_type="Bug",
                summary="Coupon field is hard to find",
                description=body,
                labels=["ux-finding"],
                custom_fields={"Severity": "High"},
            ),
            dedupe=Dedupe(key="checkout/coupon-hidden", on_duplicate="comment"),
        )
        if result.created:
            await atl.jira.issues.add_remote_link(result.issue.key, url, "Report")
        page = await atl.confluence.pages.upsert("DOCS", "Checkout report", body)
        print(result.issue.key, page.id)


asyncio.run(export())
```

`JiraClient` and `ConfluenceClient` also work independently as async context
managers. Inject an existing `httpx2.AsyncClient` via `http_client=`, or supply
a `Transport` with an async `send(request)` method via `transport=`. The caller
owns injected objects. The facade closes its own pool on exit. For DI, keep
one facade per site and authorization grant in application scope and provide
its two product clients separately.

## Working with issues

- `jira.meta.issue_types(project)`, `jira.meta.fields(project, issue_type_id)`
  and `jira.issues.search(jql)` are lazy async iterators. Use `async for`.
- `jira.issues.create(issue)` resolves issue type names and custom field
  display names. Numeric type IDs and `customfield_10042` also work. The
  resolver checks required fields, defaults and allowed values before the
  POST. Unambiguous select options are sent by ID. Use a field ID when names
  collide. Set `metadata_ttl` in seconds (default 300), or call
  `jira.issues.resolver.clear()` after an administrator changes a screen.
- `jira.issues.get(key, fields=["summary", "labels"])` returns an `Issue`.
  Use `issue.fields.summary` for typed values and `issue.fields.raw` for
  unmodeled fields. `IssueRef.url` is Jira's API self link.
- `jira.issues.update(key, IssueUpdate(labels=["triaged"]))` replaces labels.
  Omitted fields stay unchanged. Set `assignee_account_id=None` to clear
  an assignee. Use account IDs for assignments. Named custom fields trigger
  a project and issue type lookup. For edit-only fields use their IDs with
  Jira wire values.
- `jira.issues.add_comment(key, body)` accepts an ADF document.
  `jira.attachments.upload(key, [path])` accepts paths and buffers the
  multipart request for replay. Account for file size when uploading a batch.

### Duplicate checks

`ensure` hashes the stable key with SHA-256 and uses the first 12 hex digits
in an `fp-?` label. It searches the project for matching issues outside the
Done category. On a hit, `on_duplicate="skip"` returns the existing issue
and `"comment"` adds the submitted description or a paragraph with the
summary. The returned `CreateResult.created` distinguishes the two outcomes.

To keep the fingerprint out of labels, pass
`Dedupe(key="checkout/coupon-hidden", strategy=CustomFieldFingerprint("Fingerprint"))`
from `atlassify.jira`. Configure a searchable text field on the create screen.
The client verifies the field value after JQL phrase search. Implement
`DedupeStrategy.prepare` to supply a different predicate and create payload.

Jira search is eventually consistent. A single client serializes matching
calls and remembers up to 1,024 recent creates for `dedupe_ttl` seconds
(default 30). Reuse it for a batch. Separate clients or processes can still
race. Set the TTL to zero to always query Jira.

## Documents and pages

The builder includes `doc`, `p`, `h`, `ul`, `ol`, `li`, `blockquote`, `panel`,
`rule`, `code_block`, `expand` and tables built with `table(tr(th("Name")),
tr(td("Value")))`. Inline nodes include `text`, `hard_break`, `mention`,
`status` and `inline_card`. Use `b`, `em`, `code`, `strike`, `underline` and
`link` for marks. See `atlassify.adf.nodes` for their typed models.

Pass the same `Doc` to both clients. Jira receives `body.model_dump()`.
Confluence receives `body.to_json_string()` in an `atlas_doc_format` envelope.
Incoming documents with unsupported nodes remain available as dictionaries.
Request models reject extra fields. Every response exposes its original `raw` mapping.

- `confluence.spaces.get_by_key("DOCS")` resolves a space.
  `pages.upsert(space, title, body, parent_id=...)` accepts a space, a numeric
  space ID or a key. An exact current title match in that space gets updated.
- `pages.create(PageCreate(space_id="7", title="Report", body=body))` creates
  a page. `pages.get(page_id, body=True)` requests ADF content.
- `pages.update(page_id, PageUpdate(title="Report", body=body))` fetches the
  current version and increments it. Supply the **next** version explicitly
  to skip the read. A concurrent edit can raise `Conflict`. Fetch the latest
  version before reconciling changes.
- `pages.children(page_id)` follows cursor links lazily. Atlassian marks the
  [child pages endpoint](https://developer.atlassian.com/cloud/confluence/rest/v2/api-group-children/#api-pages-id-children-get)
  deprecated. `confluence.attachments.upload(page_id, [path])` uses the
  [v1 create attachment endpoint](https://developer.atlassian.com/cloud/confluence/rest/v1/api-group-content---attachments/)
  alongside the [v2 page API](https://developer.atlassian.com/cloud/confluence/rest/v2/api-group-page/).

## OAuth 2.0 for customer sites

Configure both products on one [Atlassian 3LO app](https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/).
Register the exact callback URI, add the scopes below and enable sharing
under Distribution before distributing the consent link to other users.

1. Generate a random, single-use state bound to the browser session.
   Redirect to `oauth.authorization_url(client_id, redirect_uri, scopes, state)`.
   The helper includes `offline_access`. Verify the returned state in your
   callback before exchanging the code.
2. Exchange the code, persist the rotating pair and let the user choose a
   site from `accessible_resources`. Check the granted scopes for that site.
3. Reuse an `OAuth3LO` instance for a grant. The library refreshes within
   60 seconds of expiry or once after a 401 and awaits `save` before reuse.

```python
from atlassify import Atlassian, OAuth3LO, TokenStore, oauth


async def connect(
    code: str, client_id: str, secret: str, redirect_uri: str, tenant: str, store: TokenStore
) -> list[oauth.AccessibleResource]:
    tokens = await oauth.exchange_code(
        code, client_id=client_id, client_secret=secret, redirect_uri=redirect_uri
    )
    await store.save(tenant, tokens)
    return await oauth.accessible_resources(tokens.access_token)


async def read_site(
    client_id: str, secret: str, tenant: str, cloud_id: str, store: TokenStore
) -> None:
    auth = OAuth3LO(
        client_id=client_id,
        client_secret=secret,
        tenant_id=tenant,
        cloud_id=cloud_id,
        token_store=store,
    )
    async with Atlassian(auth=auth) as atl:
        async for issue in atl.jira.issues.search("project = SHOP"):
            print(issue.key)
```

Implement async `load(tenant_id) -> Tokens | None` and
`save(tenant_id, tokens) -> None`. Store `Tokens.model_dump_json()` securely
and restore with `Tokens.model_validate_json(...)`. `expires_at` is Unix time
in seconds. Use a distinct storage key per grant. `InMemoryTokenStore` shares
a refresh lock per tenant and loses its data on exit. With a custom store,
reuse the strategy or pass the same `anyio.Lock` as `refresh_lock` to strategies
for the same grant. Coordinate rotating refreshes across workers in your application.

### Scopes by operation

The table uses Jira classic scopes and Confluence granular scopes where
available. Combine rows for composite operations. The consenting account
also needs the relevant project or space permissions.

| Operation | Scopes |
| --- | --- |
| [Jira metadata and reads](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/), [JQL](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-search/) | `read:jira-work` |
| Issue create or ensure, update by field name | `read:jira-work`, `write:jira-work` |
| Plain update, [comment](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-comments/), [remote link](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-remote-links/), [attachment](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-attachments/) | `write:jira-work` |
| [Space key lookup](https://developer.atlassian.com/cloud/confluence/rest/v2/api-group-space/) | `read:space:confluence` |
| Page get, children, title search | `read:page:confluence` |
| Page create, explicit version update | `write:page:confluence` |
| Automatic version update, upsert by space ID | `read:page:confluence`, `write:page:confluence` |
| Confluence attachment upload | `write:confluence-file` (classic) or `read:content-details:confluence` and `write:attachment:confluence` |
| Live test cleanup | `write:jira-work`, `delete:page:confluence` |
| Refresh tokens | `offline_access` |

## Failures and retries

Catch `AtlassianError` for HTTP failures. Inspect `status`, `method`, `url` and
`body`. `ValidationFailed` adds `error_messages` and `field_errors`.
Other subclasses are `AuthenticationFailed`, `PermissionDenied`, `NotFound`,
`Conflict`, `RateLimited`, `ServerError` and `NetworkError`.

`RetryPolicy(max_attempts=4, base_delay=0.5, max_delay=30)` uses exponential
backoff with jitter. Rate limits honor `Retry-After` on every method.
`RateLimited.retry_after` reports the final delay. GET, PUT and DELETE retry
server and network errors. POST retries those failures only with the explicit
`idempotent=True` override, which can create duplicates. Inject async
`on_request` and `on_response` hooks on `HttpxTransport` to observe attempts.
Keep authorization headers, token bodies and customer content out of logs.

## Development and release

### House policy

Run the same static checks as CI and the offline tests with

```sh
uv sync --locked --all-extras
uv run prek run --all-files
uv run pytest --cov=atlassify
uv build
```

Run `uv run prek install` once to enable the [commit hooks](.pre-commit-config.yml)
in a checkout. The hooks check the lockfile, Ruff lint and formatting, Smelt,
ty and Pyright. They leave the source files untouched. Both type checkers
cover `src` and `tests` with Python 3.12 as the target.

The [Smelt policy](smelt.yml) keeps ADF independent of HTTP and the shared
core independent of both products. Jira and Confluence can use ADF and core.
Only the top-level facade combines both clients. Mirror a module such as
`src/atlassify/jira/meta.py` in `tests/jira/test_meta.py`.

```sh
uv run smelt context src/atlassify/jira/meta.py --guide
uv run smelt check --fail-on warning --format concise
uv run ty check --error-on-warning
uv run pyright --warnings
```

### Tests and releases

Local tests use `httpx2.MockTransport`, synthetic fixtures and the official
ADF schema. [Live tests](tests/test_live.py) are excluded by default. To run
them, choose a disposable project and space where the account can create,
edit, attach and delete content. Choose an issue type with standard required
fields and labels enabled. The tests delete the created issue and move the
test page to trash in cleanup blocks.

- Set `ATLASSIFY_SITE`, `ATLASSIFY_PROJECT`, `ATLASSIFY_SPACE`,
  `ATLASSIFY_ISSUE_TYPE` (default `Task`) and `ATLASSIFY_CLOUD_ID`.
- Basic auth uses `ATLASSIFY_EMAIL` and `ATLASSIFY_API_TOKEN`.
  OAuth uses `ATLASSIFY_CLIENT_ID`, `ATLASSIFY_CLIENT_SECRET` and a private
  `ATLASSIFY_TOKEN_FILE` (default `.atlassify-tokens.json`) containing a
  serialized `Tokens` pair. The test updates that file on rotation.
- Run `uv run pytest -m live`, or add `-k basic` or `-k oauth`.
  For nightly GitHub runs, set the site, project, issue type, space and
  cloud ID as repository variables and credentials as repository secrets.
  Use `ATLASSIFY_OAUTH_TOKENS` for the serialized pair and
  `ATLASSIFY_SECRET_WRITER` for a repository-scoped token with Secrets write
  permission so the job can replace that secret after rotation. The workflow
  runs on main when the site variable is configured, outside pull requests.

For release, configure the [PyPI trusted publisher](https://docs.pypi.org/trusted-publishers/using-a-publisher/)
for `release.yml` and the `pypi` environment. Verify both live contracts,
update the [changelog](CHANGELOG.md) and tag the matching version, e.g.
`v0.1.0`. The release workflow checks the tag and publishes the tested
source distribution and wheel using OIDC.

Versions follow SemVer. Before 1.0, minor versions may introduce breaking
changes. Markdown conversion, embedded media, OpenTelemetry and user lookup
are planned for 0.2.
