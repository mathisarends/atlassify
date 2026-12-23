import os
from contextlib import AsyncExitStack
from pathlib import Path
from typing import override
from uuid import uuid4

import anyio
import pytest
from jsonschema.protocols import Validator

from atlassify import (
    Atlassian,
    BasicTokenAuth,
    InMemoryTokenStore,
    OAuth3LO,
    Tokens,
    adf,
)
from atlassify.confluence import PageCreate, PageUpdate
from atlassify.core import API, segment
from atlassify.jira import IssueCreate, IssueUpdate

pytestmark = [pytest.mark.anyio, pytest.mark.live]


class NightlyTokenStore(InMemoryTokenStore):
    def __init__(self) -> None:
        super().__init__()
        self.in_ci = os.getenv("GITHUB_ACTIONS") == "true"
        self.path = Path(os.getenv("ATLASSIFY_TOKEN_FILE", ".atlassify-tokens.json"))

    async def seed(self) -> None:
        if self.in_ci:
            if not os.getenv("GH_TOKEN", ""):
                pytest.fail(
                    "A repository secrets writer is needed before rotating OAuth tokens"
                )
            value = os.environ["ATLASSIFY_OAUTH_TOKENS"]
        else:
            value = await anyio.Path(self.path).read_text(encoding="utf-8")
        await super().save("live", Tokens.model_validate_json(value))

    @override
    async def save(self, tenant_id: str, tokens: Tokens) -> None:
        value = tokens.model_dump_json()
        if self.in_ci:
            await anyio.run_process(
                [
                    "gh",
                    "secret",
                    "set",
                    "ATLASSIFY_OAUTH_TOKENS",
                    "--repo",
                    os.environ["GITHUB_REPOSITORY"],
                ],
                input=value.encode(),
            )
        else:
            await anyio.Path(self.path).write_text(value, encoding="utf-8")
        await super().save(tenant_id, tokens)


@pytest.mark.parametrize("mode", ["basic", "oauth"])
async def test_live_round_trip(mode: str, schema: Validator, attachment: Path) -> None:
    env = os.environ
    if mode == "basic":
        auth = BasicTokenAuth(env["ATLASSIFY_EMAIL"], env["ATLASSIFY_API_TOKEN"])
    else:
        store = NightlyTokenStore()
        await store.seed()
        auth = OAuth3LO(
            client_id=env["ATLASSIFY_CLIENT_ID"],
            client_secret=env["ATLASSIFY_CLIENT_SECRET"],
            cloud_id=env["ATLASSIFY_CLOUD_ID"],
            tenant_id="live",
            token_store=store,
        )
    # smelt: ignore-next[tests/nondeterministic-data] -- Concurrent runs need unique page titles.
    run_id = uuid4().hex
    title = f"atlassify contract {run_id}"
    body = adf.doc(adf.h(2, title), adf.p("Temporary contract test"))
    schema.validate(body.model_dump())
    async with Atlassian(auth=auth, site=env["ATLASSIFY_SITE"]) as atl:
        jira, conf = atl.jira, atl.confluence
        issue = await jira.issues.create(
            IssueCreate(
                project=env["ATLASSIFY_PROJECT"],
                issue_type=env.get("ATLASSIFY_ISSUE_TYPE") or "Task",
                summary=title,
                description=body,
            )
        )
        async with AsyncExitStack() as cleanup:
            cleanup.push_async_callback(
                API(atl, "jira").request,
                "DELETE",
                f"/rest/api/3/issue/{segment(issue.key)}",
            )
            assert (await jira.issues.get(issue.key)).fields.summary == title
            await jira.issues.update(
                issue.key, IssueUpdate(labels=["atlassify-contract"])
            )
            await jira.issues.add_comment(issue.key, body)
            await jira.issues.add_remote_link(
                issue.key, "https://example.org/", "Contract"
            )
            assert await jira.attachments.upload(issue.key, [attachment])
        space = await conf.spaces.get_by_key(env["ATLASSIFY_SPACE"])
        page = await conf.pages.create(
            PageCreate(space_id=space.id, title=title, body=body)
        )
        async with AsyncExitStack() as cleanup:
            cleanup.push_async_callback(
                API(atl, "confluence").request,
                "DELETE",
                f"/wiki/api/v2/pages/{segment(page.id)}",
            )
            fetched = await conf.pages.get(page.id, body=True)
            assert fetched.body is not None
            assert fetched.version is not None
            changed = await conf.pages.update(
                page.id, PageUpdate(title=title + " updated", body=body)
            )
            assert changed.version is not None
            assert changed.version.number == fetched.version.number + 1
            assert await conf.attachments.upload(page.id, [attachment])
