# atlassify

Build Jira Cloud issues and Confluence Cloud reports from Python 3.12+.
Both async clients share a connection pool, typed Pydantic models and an
[Atlassian Document Format (ADF) builder](https://developer.atlassian.com/cloud/jira/platform/apis/document/structure/).
An application can serve many customer sites through one OAuth app and hand a
language model a ready set of [tools](#tools-for-agents). Jira Data Center and
Server are out of scope.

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
  POST. Unambiguous select options are sent by ID, matched without regard to
  case. A rejected value lists the allowed ones. Use a field ID when names
  collide. Set `metadata_ttl` in seconds (default 300), or call
  `jira.issues.resolver.clear()` after an administrator changes a screen.
- `IssueCreate` has `components`, `fix_versions` and `due_date` next to
  `labels`, `priority`, `assignee_account_id` and `parent`. `custom_fields`
  takes any other field on the screen by display name or ID, system fields
  included, e.g. `{"Environment": "Production"}`.
- `jira.issues.get(key, fields=["summary", "labels"])` returns an `Issue`.
  Use `issue.fields.summary` for typed values and `issue.fields.raw` for
  unmodeled fields. `IssueRef.url` is Jira's API self link.
- `jira.issues.update(key, IssueUpdate(labels=["triaged"]))` replaces labels.
  Omitted fields stay unchanged. Set `assignee_account_id=None` to clear
  an assignee. Use account IDs for assignments. Named custom fields trigger
  a project and issue type lookup. For edit-only fields use their IDs with
  Jira wire values.
- `jira.issues.add_comment(key, body)` accepts an ADF document and
  `jira.issues.comments(key, newest_first=True)` iterates over the thread.
- `jira.issues.transition(key, "Done")` takes a transition ID, a transition
  name or a target status and lists the available steps when none matches.
  `jira.issues.link("SHOP-1", "SHOP-2", "Blocks")` reads as SHOP-1 blocks
  SHOP-2. `jira.issues.web_url(key)` returns the browser link.
- `jira.projects.search(query)` iterates over visible projects.
  `jira.users.assignable(project, "ann")` finds account IDs for assignments
  and `jira.users.myself()` verifies a connection.

### Screenshots and recordings

`jira.attachments.upload(key, files)` takes paths and `Upload(filename,
content)` objects, where the content is bytes or a path. A path streams from
disk in 1 MiB chunks and is read again when a rate limit or a token refresh
forces a second attempt, so a recording never sits in memory. Uploads get
five minutes to respond instead of the general 30 seconds.
`jira.attachments.settings()` reports the site's size limit.

To show an uploaded image or video inside a description or comment, turn the
attachment into a media node:

```python
from atlassify import Atlassian, Upload
from atlassify.adf import doc, p


async def comment_with_screenshot(atl: Atlassian, key: str, png: bytes) -> None:
    [shot] = await atl.jira.attachments.upload(key, [Upload("cart.png", png)])
    figure = await atl.jira.attachments.media(shot)
    await atl.jira.issues.add_comment(key, doc(p("The coupon field is below the fold."), figure))
```

Jira documents no lookup from an attachment to its media file. `media` reads
the ID from the redirect of the attachment content endpoint and raises
`AtlassianError` when Jira answers differently. Confluence returns the file ID
with the upload, so `confluence.attachments.media(page_id, attachment)` needs
no request. `adf.image(url)` embeds an image that Atlassian can fetch by URL.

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

`adf.from_markdown(text)` converts CommonMark with tables and strikethrough.
Constructs a container cannot hold in ADF, such as a heading inside a list
item, become plain paragraphs. An image turns into its own block: pass
`media={"cart.png": figure}` to place uploaded files by their Markdown
target, while http(s) targets become external images. `adf.to_markdown(doc)`
renders any ADF document, including nodes without a model here such as task
lists, dates and emoji, for a reader that cannot display ADF.

- `confluence.spaces.get_by_key("DOCS")` resolves a space and
  `confluence.spaces.all()` iterates over the visible ones.
  `pages.upsert(space, title, body, parent_id=...)` accepts a space, a numeric
  space ID or a key. An exact current title match in that space gets updated.
  `pages.find(space, title)` performs the same lookup on its own.
- `pages.search('type = page AND text ~ "checkout"')` runs CQL through the
  [v1 search endpoint](https://developer.atlassian.com/cloud/confluence/rest/v1/api-group-search/).
  `pages.web_url(page_or_hit)` returns the browser link.
- `pages.create(PageCreate(space_id="7", title="Report", body=body))` creates
  a page. `pages.get(page_id, body=True)` requests ADF content.
- `pages.update(page_id, PageUpdate(title="Report", body=body))` fetches the
  current version and increments it. Supply the **next** version explicitly
  to skip the read. A concurrent edit can raise `Conflict`. Fetch the latest
  version before reconciling changes.
- `pages.children(page_id)` follows cursor links lazily. Atlassian marks the
  [child pages endpoint](https://developer.atlassian.com/cloud/confluence/rest/v2/api-group-children/#api-pages-id-children-get)
  deprecated. `confluence.attachments.upload(page_id, files)` uses the
  [v1 create or update attachment endpoint](https://developer.atlassian.com/cloud/confluence/rest/v1/api-group-content---attachments/)
  alongside the [v2 page API](https://developer.atlassian.com/cloud/confluence/rest/v2/api-group-page/).
  A file whose name already exists on the page becomes its next version, so a
  report can be generated again.

## OAuth 2.0 for customer sites

Configure both products on one [Atlassian 3LO app](https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/).
Register the exact callback URI, add the scopes below and enable sharing
under Distribution before distributing the consent link to other users.
Everything the application does on a site happens as the consenting account,
so consider a dedicated account per customer.

Keep one `OAuthApp` in application scope. It shares a connection pool and
caches one client per tenant and site, including its field metadata.

1. Generate a random, single-use state bound to the browser session.
   Redirect to `app.authorization_url(redirect_uri, scopes, state)`.
   The helper includes `offline_access`. Verify the returned state in your
   callback before exchanging the code.
2. `app.connect(tenant, code, redirect_uri=...)` exchanges the code, stores
   the rotating pair and returns the sites the grant covers, each once with
   its merged scopes. Let the user choose one and keep its `cloud_id` and `url`.
3. `app.site(tenant, cloud_id, url=url)` returns the client for every later
   request. The URL enables browser links such as `jira.issues.web_url(key)`.

```python
from atlassify import OAuthApp, ReauthorizationRequired, TokenStore, oauth


def build(client_id: str, secret: str, store: TokenStore) -> OAuthApp:
    return OAuthApp(client_id=client_id, client_secret=secret, token_store=store)


async def connect(
    app: OAuthApp, tenant: str, code: str, redirect_uri: str
) -> list[oauth.AccessibleResource]:
    return await app.connect(tenant, code, redirect_uri=redirect_uri)


async def read_site(app: OAuthApp, tenant: str, cloud_id: str, url: str) -> None:
    atl = app.site(tenant, cloud_id, url=url)
    try:
        async for issue in atl.jira.issues.search("project = SHOP"):
            print(issue.key, atl.jira.issues.web_url(issue.key))
    except ReauthorizationRequired:
        app.forget(tenant)  # Ask the user to connect Atlassian again.
```

The strategy keeps a valid pair in memory and reads the store only when the
access token is within 60 seconds of expiry or was rejected with a 401.
`ReauthorizationRequired` means the grant is missing, expired after 90 days
without use, or revoked. `InsufficientScope` means the grant lacks a scope
for the operation. Atlassian reports that as a 401, which the client does not
answer with a refresh.

Implement three members on a token store: async `load(tenant_id) -> Tokens | None`,
async `save(tenant_id, tokens) -> None` and `lock(tenant_id)`, which returns an
async context manager that serializes rotation for that tenant. Store
`Tokens.model_dump_json()` securely and restore with
`Tokens.model_validate_json(...)`. `expires_at` is Unix time in seconds and
`scopes` holds the granted scopes. Use a distinct storage key per grant.

- In one process, inherit `TenantLocks` for `lock`, as `InMemoryTokenStore` does.
- With several workers, return a lock they share, e.g. a Postgres advisory
  lock or a Redis lock. The strategy loads the pair again inside the lock, so
  a worker that waited uses the pair another worker just rotated.

`OAuth3LO` and the functions in `atlassify.oauth` remain available for
custom wiring. `oauth.accessible_resources` returns Atlassian's raw list with
one entry per product, `oauth.accessible_sites` the merged one.

### API tokens

`BasicTokenAuth(email, api_token)` with `Atlassian(site="example", auth=auth)`
addresses the site directly. An
[API token with scopes](https://support.atlassian.com/atlassian-account/docs/manage-api-tokens-for-your-atlassian-account/)
only works through Atlassian's gateway. Pass the site's cloud ID for it:
`BasicTokenAuth(email, api_token, cloud_id="...")`, and keep `site=` for
browser links.

### Scopes by operation

The table uses Jira classic scopes and Confluence granular scopes where
available. Combine rows for composite operations. The consenting account
also needs the relevant project or space permissions.

| Operation | Scopes |
| --- | --- |
| [Jira metadata and reads](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/), [JQL](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-search/), projects, comments, transitions, link types, media nodes | `read:jira-work` |
| Issue create or ensure, update by field name, transition by name | `read:jira-work`, `write:jira-work` |
| Plain update, [comment](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-comments/), [remote link](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-remote-links/), issue link, [attachment](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-attachments/) | `write:jira-work` |
| `users.myself`, `users.assignable` | `read:jira-user` |
| [Space lookup and list](https://developer.atlassian.com/cloud/confluence/rest/v2/api-group-space/) | `read:space:confluence` |
| Page get, children, title search | `read:page:confluence` |
| CQL search | `search:confluence` |
| Page create, explicit version update | `write:page:confluence` |
| Automatic version update, upsert by space ID | `read:page:confluence`, `write:page:confluence` |
| Confluence attachment upload | `write:confluence-file` (classic) or `read:content-details:confluence` and `write:attachment:confluence` |
| Live test cleanup | `write:jira-work`, `delete:page:confluence` |
| Refresh tokens | `offline_access` |

## Tools for agents

`atlassify.tools` wraps both clients in tools with flat arguments and Markdown
text, so a model never writes ADF. Build one `Toolkit` per tenant site from the
products that tenant connected:

```python
from pathlib import Path

from atlassify import Atlassian
from atlassify.tools import DirectoryUploads, Toolkit


async def file_finding(atl: Atlassian, run_dir: Path) -> str:
    kit = Toolkit(jira=atl.jira, confluence=atl.confluence, uploads=DirectoryUploads(run_dir))
    result = await kit.call(
        "jira_create_issue",
        {
            "project": "SHOP",
            "issue_type": "Bug",
            "summary": "Coupon field is hard to find",
            "description": "3 of 5 users missed it.\n\n![Cart](cart.png)",
            "attachments": ["cart.png", "session.mp4"],
            "dedupe_key": "checkout/coupon-hidden",
        },
    )
    return result.text
```

- `kit.tools` lists `Tool` objects with `name`, `description`, `input_schema`
  (JSON Schema) and `read_only`. Pass `read_only=True` to offer only reads,
  or leave out `jira=` or `confluence=` for a grant without that product.
- `kit.call(name, arguments)` never raises for a tool failure. `ToolResult.text`
  is JSON for the model. On failure it holds an `error` kind such as
  `validation_failed`, `not_found`, `insufficient_scope` or
  `reauthorization_required`, the message, field errors and a hint whether a
  retry makes sense. `ToolResult.error` keeps the exception for the host.
- A model chooses the attachment names, so `uploads` decides what it can send
  to a customer's site. `DirectoryUploads(folder)` resolves names inside one
  folder, e.g. a run's screenshots and recordings, and refuses everything
  else. Supply your own `async (name) -> Upload` to read from object storage.
  Without `uploads`, attachment arguments are refused.
- Attached files that the Markdown references as `![alt](name)` are shown at
  that spot. `jira_create_issue` creates the issue, uploads the files and
  then writes the description again with the media in place. If the upload
  fails, the result still reports the created key with an `attachment_error`.

| Tools | Purpose |
| --- | --- |
| `jira_whoami`, `jira_list_projects`, `jira_list_issue_types`, `jira_describe_fields`, `jira_find_users` | Discover a site before writing to it |
| `jira_search_issues`, `jira_get_issue` | Read issues, with descriptions and comments as Markdown |
| `jira_create_issue`, `jira_update_issue`, `jira_add_comment`, `jira_attach_files`, `jira_transition_issue`, `jira_link_issues` | Write |
| `confluence_list_spaces`, `confluence_search_pages`, `confluence_get_page` | Read pages as Markdown |
| `confluence_upsert_page` | Create a page or replace the one with the same title |

The tools are plain data and one coroutine, so they fit any agent framework.
With the low-level server of the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 2.x:

```python
from mcp.server import Server, ServerRequestContext
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
)

from atlassify.tools import Toolkit


def mcp_server(kit: Toolkit) -> Server:
    async def list_tools(
        ctx: ServerRequestContext, params: PaginatedRequestParams | None
    ) -> ListToolsResult:
        tools = [
            Tool(name=t.name, description=t.description, input_schema=t.input_schema)
            for t in kit.tools
        ]
        return ListToolsResult(tools=tools)

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        result = await kit.call(params.name, params.arguments)
        return CallToolResult(
            content=[TextContent(type="text", text=result.text)],
            is_error=result.is_error,
        )

    return Server("atlassify", on_list_tools=list_tools, on_call_tool=call_tool)
```

## Failures and retries

Catch `AtlassianError` for HTTP failures. Inspect `status`, `method`, `url` and
`body`. `ValidationFailed` adds `error_messages` and `field_errors`.
Other subclasses are `AuthenticationFailed`, `PermissionDenied`, `NotFound`,
`Conflict`, `RateLimited`, `ServerError` and `NetworkError`.
`ReauthorizationRequired` refines `AuthenticationFailed` and
`InsufficientScope` refines `PermissionDenied`.

`RetryPolicy(max_attempts=4, base_delay=0.5, max_delay=30)` uses exponential
backoff with jitter. Rate limits honor `Retry-After` on every method up to
`max_retry_after` seconds (default 60). A longer wait raises `RateLimited`
at once, and `RateLimited.retry_after` reports the requested delay. GET, PUT and DELETE retry
server and network errors. POST retries those failures only with the explicit
`idempotent=True` override, which can create duplicates. Inject async
`on_request` and `on_response` hooks on `HttpxTransport` to observe attempts.
An upload request carries a stream, so a hook cannot read its body.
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
The agent tools build on the product clients and nothing imports them.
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
changes. OpenTelemetry is planned for 0.2.
