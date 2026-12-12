from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx2 as http
import pytest

from atlassify import Atlassian, ValidationFailed
from atlassify.jira import IssueCreate, IssueUpdate
from tests.conftest import Server, fixture

pytestmark = pytest.mark.anyio
ISSUE = "/rest/api/3/issue"
META = ISSUE + "/createmeta/SHOP/issuetypes"
KEY = ISSUE + "/SHOP-12"
SEARCH = "/rest/api/3/search/jql"


@pytest.mark.parametrize(
    ("operation", "method", "path"),
    [
        ("create", "POST", ISSUE),
        ("get", "GET", KEY),
        ("update", "PUT", KEY),
        ("search", "GET", SEARCH),
        ("comment", "POST", KEY + "/comment"),
        ("link", "POST", KEY + "/remotelink"),
        ("attachments", "POST", KEY + "/attachments"),
        ("types", "GET", META),
        ("fields", "GET", META + "/1"),
    ],
)
async def test_endpoint_errors(
    atl: Atlassian,
    server: Server,
    ticket: IssueCreate,
    attachment: Path,
    operation: str,
    method: str,
    path: str,
) -> None:
    jira = atl.jira
    description = ticket.description
    assert description is not None
    if operation == "create":
        server.queue("jira/types", "jira/fields")
    server.queue(http.Response(400, json=fixture("jira/error")))
    calls: dict[str, Callable[[], Awaitable[object]]] = {
        "create": lambda: jira.issues.create(ticket),
        "get": lambda: jira.issues.get("SHOP-12"),
        "update": lambda: jira.issues.update("SHOP-12", IssueUpdate(summary="new")),
        "search": lambda: anext(jira.issues.search("a")),
        "comment": lambda: jira.issues.add_comment("SHOP-12", description),
        "link": lambda: jira.issues.add_remote_link("SHOP-12", "url", "title"),
        "attachments": lambda: jira.attachments.upload("SHOP-12", [attachment]),
        "types": lambda: anext(jira.meta.issue_types("SHOP")),
        "fields": lambda: anext(jira.meta.fields("SHOP", "1")),
    }
    with pytest.raises(ValidationFailed) as ctx:
        await calls[operation]()
    assert server.routes[-1] == (method, path)
    assert ctx.value.field_errors["summary"] == "Must provide a summary"
