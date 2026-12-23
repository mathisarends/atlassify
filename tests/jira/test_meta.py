import pytest
from pydantic import ValidationError

from atlassify import Atlassian, ValidationFailed
from atlassify.jira import IssueCreate, cache
from tests.conftest import Server

pytestmark = pytest.mark.anyio
META = "/rest/api/3/issue/createmeta/SHOP/issuetypes"


async def test_meta_offset_and_expiry(
    atl: Atlassian, server: Server, ticket: IssueCreate, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 0.0
    monkeypatch.setattr(cache, "monotonic", lambda: now)
    server.queue(
        {"issueTypes": [{"id": "2", "name": "Task"}], "isLast": False, "startAt": 0},
        {"values": [{"id": "1", "name": "Bug"}], "isLast": True, "startAt": 1},
        "jira/fields",
        "jira/created",
        "jira/types",
        "jira/fields",
        "jira/created",
    )
    await atl.jira.issues.create(ticket)
    now += 301
    await atl.jira.issues.create(ticket)
    assert server.requests[1].url.params["startAt"] == "1"
    assert server.routes.count(("GET", META)) == 3
    assert server.routes.count(("GET", META + "/1")) == 2


@pytest.mark.parametrize(
    ("custom", "message"),
    [
        ({}, "Severity is required"),
        ({"Severity": "Unknown"}, "not allowed for Severity. Allowed: High, Low"),
        ({"Missing": "High"}, "Unknown or ambiguous"),
        ({"customfield_10042": "Low", "Severity": "High"}, "Duplicate field"),
    ],
)
async def test_local_validation(
    atl: Atlassian,
    server: Server,
    ticket: IssueCreate,
    custom: dict[str, str],
    message: str,
) -> None:
    server.queue("jira/fields")
    data = ticket.model_copy(update={"issue_type": "1", "custom_fields": custom})
    with pytest.raises(ValidationFailed, match=message) as ctx:
        await atl.jira.issues.create(data)
    assert ctx.value.field_errors
    assert ctx.value.status == 400
    assert server.routes == [("GET", META + "/1")]


async def test_unknown_type_and_strict_models(
    atl: Atlassian, server: Server, ticket: IssueCreate
) -> None:
    server.queue({"issueTypes": []})
    with pytest.raises(ValidationFailed, match="Bug"):
        await atl.jira.issues.create(ticket)
    with pytest.raises(ValidationError):
        IssueCreate.model_validate({**ticket.model_dump(), "typo": 1})


async def test_explicit_cache_clear_refetches_type_and_fields(
    atl: Atlassian, server: Server, ticket: IssueCreate
) -> None:
    resolver = atl.jira.issues.resolver
    server.queue("jira/types", "jira/fields", "jira/types", "jira/fields")
    before = await resolver.create_fields(ticket)
    resolver.clear()
    assert await resolver.create_fields(ticket) == before
    assert server.routes == [("GET", META), ("GET", META + "/1")] * 2


async def test_option_identifiers_must_match_the_same_entry(
    atl: Atlassian, server: Server, ticket: IssueCreate
) -> None:
    resolver = atl.jira.issues.resolver
    server.queue("jira/types", "jira/fields")
    ticket.custom_fields["Severity"] = {"id": 2, "value": "High"}
    fields = await resolver.create_fields(ticket)
    assert fields["customfield_10042"] == {"id": 2, "value": "High"}
    ticket.custom_fields["Severity"] = {"id": 2, "value": "Low"}
    with pytest.raises(ValidationFailed, match="not allowed"):
        await resolver.create_fields(ticket)
