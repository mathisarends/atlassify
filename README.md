# atlassify

![CI](https://github.com/mathisarends/atlassify/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13%20%7C%203.14%20%7C%203.15-blue)

Typed async Python clients for Jira Cloud and Confluence Cloud. Write issues and
pages in Markdown, attach screenshots and recordings, connect many customer
sites through one OAuth app, and hand a language model a ready set of
[tools](#tools-for-agents).

Jira Data Center and Server are out of scope.

## Installation

Requires Python 3.12+. The package is not on PyPI yet, so install it from GitHub:

```bash
uv add git+https://github.com/mathisarends/atlassify
```

## Quickstart

`site` is the slug of `example.atlassian.net`. Create an
[API token](https://id.atlassian.com/manage-profile/security/api-tokens) for
the account, and change the project, issue type, field and space to ones on
your site.

```python
import asyncio
import os
from pathlib import Path

from atlassify import Atlassian, BasicTokenAuth, adf
from atlassify.jira import IssueCreate

REPORT = """
**3 of 5 users** missed the coupon field.

1. Open the cart
2. Check out
"""


async def main() -> None:
    auth = BasicTokenAuth(os.environ["ATLASSIFY_EMAIL"], os.environ["ATLASSIFY_API_TOKEN"])
    body = adf.from_markdown(REPORT)
    async with Atlassian(site="example", auth=auth) as atl:
        issue = await atl.jira.issues.create(
            IssueCreate(
                project="SHOP",
                issue_type="Bug",
                summary="Coupon field is hard to find",
                description=body,
                custom_fields={"Severity": "High"},
            )
        )
        await atl.jira.attachments.upload(issue.key, [Path("cart.png"), Path("session.mp4")])
        page = await atl.confluence.pages.upsert("DOCS", "Checkout report", body)
        print(atl.jira.issues.web_url(issue.key), atl.confluence.pages.web_url(page))


asyncio.run(main())
```

## What the clients can do

| Area | Methods |
| --- | --- |
| `jira.issues` | `create`, `ensure`, `get`, `update`, `search`, `transition`, `link`, `add_comment`, `comments`, `add_remote_link`, `web_url` |
| `jira.attachments` | `upload`, `media`, `settings` |
| `jira.meta` | `issue_types`, `fields` |
| `jira.projects`, `jira.users` | `search`, `assignable`, `myself` |
| `confluence.pages` | `create`, `get`, `update`, `upsert`, `find`, `search`, `children`, `web_url` |
| `confluence.spaces` | `get_by_key`, `all` |
| `confluence.attachments` | `upload`, `media` |

**Names instead of IDs.** `create` resolves issue types, custom fields and
select options by display name and checks required fields before the request.
A rejected value lists the allowed ones.

**No duplicates.** `issues.ensure(issue, dedupe=Dedupe(key="checkout/coupon"))`
returns the open issue created earlier with the same key, or comments on it.

**Reports can run again.** `pages.upsert` updates the page with the same title,
and an attachment whose name already exists becomes its next version.

**Lists are lazy.** Searches and listings are async iterators; use `async for`.

More in the [Jira](https://github.com/mathisarends/atlassify/blob/main/docs/jira.md)
and [Confluence](https://github.com/mathisarends/atlassify/blob/main/docs/confluence.md) guides.

## Text and media

`adf.from_markdown(text)` converts CommonMark with tables and strikethrough to
the Atlassian Document Format, and `adf.to_markdown(doc)` renders any document
back for a reader that cannot display it. For panels, status lozenges and
mentions, use the builder: `doc`, `p`, `h`, `panel`, `status`, `table` and more
in `atlassify.adf`.

Uploads take paths or `Upload(filename, content)`. A path streams from disk, so
a recording never sits in memory. To show a file inside a text, turn the
attachment into a media node:

```python
from atlassify import Atlassian, Upload, adf


async def comment_with_screenshot(atl: Atlassian, key: str, png: bytes) -> None:
    [shot] = await atl.jira.attachments.upload(key, [Upload("cart.png", png)])
    figure = await atl.jira.attachments.media(shot)
    text = "The coupon field is below the fold.\n\n![Cart](cart.png)"
    await atl.jira.issues.add_comment(key, adf.from_markdown(text, media={"cart.png": figure}))
```

## OAuth for customer sites

One [Atlassian 3LO app](https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/)
serves every customer. Keep one `OAuthApp` in application scope; it shares a
connection pool and caches one client per tenant and site.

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

1. Redirect the user to `app.authorization_url(redirect_uri, scopes, state)`
   and verify the returned state in your callback.
2. `app.connect(...)` exchanges the code, stores the tokens and returns the
   sites the grant covers. Keep the chosen site's `cloud_id` and `url`.
3. `app.site(...)` returns the client for every later request and refreshes
   tokens on its own.

`ReauthorizationRequired` means the grant is missing, expired or revoked.
`InsufficientScope` means it lacks a scope for the operation. The
[OAuth guide](https://github.com/mathisarends/atlassify/blob/main/docs/oauth.md)
covers token stores, several workers, API tokens and the scopes per operation.

## Tools for agents

`atlassify.tools` wraps both clients in tools with flat arguments and Markdown
text, so a model never writes ADF. Build one `Toolkit` per tenant site:

```python
from pathlib import Path

from atlassify import Atlassian
from atlassify.tools import DirectoryUploads, Toolkit


async def report_issue(atl: Atlassian, run_dir: Path) -> str:
    kit = Toolkit(jira=atl.jira, confluence=atl.confluence, uploads=DirectoryUploads(run_dir))
    result = await kit.call(
        "jira_create_issue",
        {
            "project": "SHOP",
            "issue_type": "Bug",
            "summary": "Coupon field is hard to find",
            "description": "3 of 5 users missed it.\n\n![Cart](cart.png)",
            "attachments": ["cart.png", "session.mp4"],
            "dedupe_key": "checkout/coupon",
        },
    )
    return result.text
```

| Tools | Purpose |
| --- | --- |
| `jira_whoami`, `jira_list_projects`, `jira_list_issue_types`, `jira_describe_fields`, `jira_find_users` | Discover a site before writing to it |
| `jira_search_issues`, `jira_get_issue` | Read issues, with descriptions and comments as Markdown |
| `jira_create_issue`, `jira_update_issue`, `jira_add_comment`, `jira_attach_files`, `jira_transition_issue`, `jira_link_issues` | Write |
| `confluence_list_spaces`, `confluence_search_pages`, `confluence_get_page` | Read pages as Markdown |
| `confluence_upsert_page` | Create a page or replace the one with the same title |

- **Plain data.** `kit.tools` lists `Tool` objects with `name`, `description`,
  `input_schema` (JSON Schema) and `read_only`. Pass `read_only=True` to offer
  only reads, or leave out a product the tenant did not connect.
- **Failures are answers.** `kit.call` never raises for a tool failure.
  `result.text` is JSON for the model with an `error` kind such as
  `validation_failed` or `insufficient_scope`, field errors and a hint whether
  a retry makes sense. `result.error` keeps the exception for the host.
- **You decide what can be uploaded.** A model chooses the attachment names.
  `DirectoryUploads(folder)` resolves them inside one folder and refuses
  everything else; supply your own `async (name) -> Upload` for object storage.
- **Images land in the text.** An attached file that the Markdown references
  as `![alt](name)` is shown at that spot.

The tools fit any agent framework. With the low-level server of the
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 2.x:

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

## Errors and retries

Every HTTP failure derives from `AtlassianError` and carries `status`,
`method`, `url` and `body`. The subclasses are `ValidationFailed` (with
`field_errors`), `AuthenticationFailed`, `PermissionDenied`, `NotFound`,
`Conflict`, `RateLimited`, `ServerError` and `NetworkError`.

Rate limits honor `Retry-After` on every method. GET, PUT and DELETE also
retry server and network errors with exponential backoff; POST does so only
with `idempotent=True`, which can create duplicates. Tune it with
`RetryPolicy(max_attempts=4, base_delay=0.5, max_delay=30, max_retry_after=60)`.

To bring your own HTTP stack, pass `http_client=` (an `httpx2.AsyncClient`) or
`transport=` to any client. The caller owns injected objects.

## More

[Changelog](https://github.com/mathisarends/atlassify/blob/main/CHANGELOG.md) ·
[Contributing](https://github.com/mathisarends/atlassify/blob/main/CONTRIBUTING.md)

Versions follow SemVer. Before 1.0, minor versions may introduce breaking changes.
