import re

import anyio
import pytest

from atlassify import Atlassian
from atlassify.jira import CreateResult, CustomFieldFingerprint, Dedupe, IssueCreate
from tests.conftest import Server, fixture

pytestmark = pytest.mark.anyio
KEY = "/rest/api/3/issue/SHOP-12"
SEARCH = "/rest/api/3/search/jql"


async def test_ensure_concurrent(
    atl: Atlassian, server: Server, ticket: IssueCreate
) -> None:
    server.queue({"issues": []}, "jira/types", "jira/fields", "jira/created")
    dedupe = Dedupe("checkout/hidden")
    results: list[CreateResult] = []

    async def ensure() -> None:
        results.append(await atl.jira.issues.ensure(ticket, dedupe=dedupe))

    async with anyio.create_task_group() as group:
        for _ in range(8):
            group.start_soon(ensure)
    assert sum(r.created for r in results) == 1
    assert {r.issue.key for r in results} == {"SHOP-12"}
    assert server.routes[0] == ("GET", SEARCH)
    fp = dedupe.fingerprint
    assert re.fullmatch("fp-[0-9a-f]{12}", fp)
    assert (
        server.requests[0].url.params["jql"]
        == f'project = "SHOP" AND labels = "{fp}" AND statusCategory != Done'
    )
    assert server.payload()["fields"]["labels"] == ["ux", fp]
    assert ticket.labels == ["ux"]


async def test_existing_comment_and_skip(
    atl: Atlassian, server: Server, ticket: IssueCreate
) -> None:
    server.queue("jira/search", "jira/comment", "jira/search")
    for action in ("comment", "skip"):
        result = await atl.jira.issues.ensure(
            ticket, dedupe=Dedupe("key", on_duplicate=action)
        )
        assert not result.created
        assert result.issue.key == "SHOP-12"
    assert server.routes == [
        ("GET", SEARCH),
        ("POST", KEY + "/comment"),
        ("GET", SEARCH),
    ]
    assert ticket.description is not None
    assert server.payload(1) == {"body": ticket.description.model_dump()}


async def test_custom_field_fingerprint(
    atl: Atlassian, server: Server, ticket: IssueCreate
) -> None:
    dedupe = Dedupe("key", strategy=CustomFieldFingerprint("Fingerprint"))
    server.queue("jira/types", "jira/fields", "jira/search", "jira/created")
    result = await atl.jira.issues.ensure(ticket, dedupe=dedupe)
    assert result.created
    assert "cf[10045] ~" in server.requests[2].url.params["jql"]
    fields = server.payload()["fields"]
    assert fields["labels"] == ["ux"]
    assert fields["customfield_10045"] == dedupe.fingerprint
    other = Dedupe("another", strategy=CustomFieldFingerprint("customfield_10045"))
    hit = fixture("jira/search")
    hit["issues"][0]["fields"]["customfield_10045"] = other.fingerprint
    server.queue(hit)
    assert not (await atl.jira.issues.ensure(ticket, dedupe=other)).created
