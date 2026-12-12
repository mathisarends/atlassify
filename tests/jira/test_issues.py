import httpx2 as http
import pytest

from atlassify import Atlassian, ValidationFailed, adf
from atlassify.jira import IssueCreate, IssueUpdate
from tests.conftest import Server, fixture

pytestmark = pytest.mark.anyio
ISSUE = "/rest/api/3/issue"
META = ISSUE + "/createmeta/SHOP/issuetypes"
KEY = ISSUE + "/SHOP-12"
SEARCH = "/rest/api/3/search/jql"


async def test_string_field_and_rich_custom_value(
    atl: Atlassian, server: Server, ticket: IssueCreate
) -> None:
    server.queue("jira/issue", http.Response(204), "jira/issue", "jira/fields")
    jira = atl.jira
    await jira.issues.get("SHOP-12", fields="summary")
    assert server.requests[0].url.params["fields"] == "summary"
    await jira.issues.update(
        "SHOP-12", IssueUpdate(custom_fields={"customfield_10050": ticket.description})
    )
    assert ticket.description is not None
    assert server.payload()["fields"]["customfield_10050"] == ticket.description.model_dump()
    with pytest.raises(ValidationFailed) as ctx:
        await jira.issues.update("SHOP-12", IssueUpdate(custom_fields={"Severity": "Unknown"}))
    assert ctx.value.method == "PUT"
    assert ctx.value.url.endswith(KEY)


async def test_create_and_cache(atl: Atlassian, server: Server, ticket: IssueCreate) -> None:
    server.queue("jira/types", "jira/fields", "jira/created", "jira/created")
    for _ in range(2):
        ref = await atl.jira.issues.create(ticket)
        assert (ref.key, ref.id, ref.url) == ("SHOP-12", "10011", fixture("jira/created")["self"])
    assert server.routes == [("GET", META), ("GET", META + "/1"), ("POST", ISSUE), ("POST", ISSUE)]
    assert dict(server.requests[0].url.params) == {"startAt": "0", "maxResults": "50"}
    assert ticket.description is not None
    assert server.payload() == {
        "fields": {
            "project": {"key": "SHOP"},
            "issuetype": {"id": "1"},
            "summary": "Coupon",
            "description": ticket.description.model_dump(),
            "assignee": {"accountId": "abc"},
            "priority": {"name": "Highest"},
            "parent": {"key": "SHOP-1"},
            "labels": ["ux"],
            "customfield_10042": {"id": "2"},
            "customfield_10048": [{"value": "Cart"}, {"value": "Login"}],
        }
    }
    assert "Severity" in ticket.custom_fields


async def test_read_update_and_links(atl: Atlassian, server: Server) -> None:
    server.queue(
        "jira/issue",
        http.Response(204),
        "jira/link",
        "jira/issue",
        "jira/fields",
        http.Response(204),
    )
    jira = atl.jira
    issue = await jira.issues.get("SHOP-12", fields=["summary", "labels"])
    assert issue.raw["expand"] == "names"
    assert issue.fields.raw["customfield_10042"] == {"value": "High"}
    assert issue.fields.assignee is not None
    assert issue.fields.assignee.account_id == "abc"
    assert isinstance(issue.fields.description, adf.Doc)
    assert server.requests[0].url.params["fields"] == "summary,labels"
    await jira.issues.update(issue.key, IssueUpdate(labels=["done"], assignee_account_id=None))
    assert server.payload() == {"fields": {"labels": ["done"], "assignee": None}}
    link = await jira.issues.add_remote_link(issue.key, "https://example.test", "Report")
    assert link.id == "7"
    assert server.payload() == {"object": {"url": "https://example.test", "title": "Report"}}
    await jira.issues.update(issue.key, IssueUpdate(custom_fields={"Severity": "Low"}))
    assert server.payload() == {"fields": {"customfield_10042": {"id": "1"}}}
    assert server.routes == [
        ("GET", KEY),
        ("PUT", KEY),
        ("POST", KEY + "/remotelink"),
        ("GET", KEY),
        ("GET", META + "/1"),
        ("PUT", KEY),
    ]


async def test_search_is_lazy(atl: Atlassian, server: Server) -> None:
    server.queue({"issues": [fixture("jira/issue")], "nextPageToken": "a+b"}, "jira/search")
    issues = atl.jira.issues.search("project = SHOP", max_results=1)
    assert not server.requests
    assert [i.key async for i in issues] == ["SHOP-12", "SHOP-12"]
    assert server.requests[-1].url.params["nextPageToken"] == "a+b"
    assert server.requests[-1].url.params["jql"] == "project = SHOP"
