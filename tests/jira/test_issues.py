from datetime import date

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
    assert (
        server.payload()["fields"]["customfield_10050"]
        == ticket.description.model_dump()
    )
    with pytest.raises(ValidationFailed) as ctx:
        await jira.issues.update(
            "SHOP-12", IssueUpdate(custom_fields={"Severity": "Unknown"})
        )
    assert ctx.value.method == "PUT"
    assert ctx.value.url.endswith(KEY)


async def test_create_and_cache(
    atl: Atlassian, server: Server, ticket: IssueCreate
) -> None:
    server.queue("jira/types", "jira/fields", "jira/created", "jira/created")
    for _ in range(2):
        ref = await atl.jira.issues.create(ticket)
        assert (ref.key, ref.id, ref.url) == (
            "SHOP-12",
            "10011",
            fixture("jira/created")["self"],
        )
    assert server.routes == [
        ("GET", META),
        ("GET", META + "/1"),
        ("POST", ISSUE),
        ("POST", ISSUE),
    ]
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
    await jira.issues.update(
        issue.key, IssueUpdate(labels=["done"], assignee_account_id=None)
    )
    assert server.payload() == {"fields": {"labels": ["done"], "assignee": None}}
    link = await jira.issues.add_remote_link(
        issue.key, "https://example.test", "Report"
    )
    assert link.id == "7"
    assert server.payload() == {
        "object": {"url": "https://example.test", "title": "Report"}
    }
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
    server.queue(
        {"issues": [fixture("jira/issue")], "nextPageToken": "a+b"}, "jira/search"
    )
    issues = atl.jira.issues.search("project = SHOP", max_results=1)
    assert not server.requests
    assert [i.key async for i in issues] == ["SHOP-12", "SHOP-12"]
    assert server.requests[-1].url.params["nextPageToken"] == "a+b"
    assert server.requests[-1].url.params["jql"] == "project = SHOP"


async def test_required_system_fields_can_be_supplied(
    atl: Atlassian, server: Server
) -> None:
    components = {
        "fieldId": "components",
        "name": "Components",
        "required": True,
        "allowedValues": [{"id": "10000", "name": "Backend"}],
    }
    versions = {
        "fieldId": "fixVersions",
        "name": "Fix versions",
        "allowedValues": [{"name": "1.0"}],
    }
    environment = {"fieldId": "environment", "name": "Environment"}
    server.queue(
        {"fields": [components, versions, environment]}, "jira/created", "jira/created"
    )
    issue = IssueCreate(
        project="SHOP",
        issue_type="1",
        summary="Coupon",
        components=["Backend"],
        fix_versions=["1.0"],
        due_date=date(2026, 12, 31),
        custom_fields={"Environment": "Production"},
    )
    await atl.jira.issues.create(issue)
    assert server.payload() == {
        "fields": {
            "project": {"key": "SHOP"},
            "issuetype": {"id": "1"},
            "summary": "Coupon",
            "components": [{"name": "Backend"}],
            "fixVersions": [{"name": "1.0"}],
            "duedate": "2026-12-31",
            "environment": "Production",
        }
    }
    by_name = issue.model_copy(
        update={"components": [], "custom_fields": {"Components": ["backend"]}}
    )
    await atl.jira.issues.create(by_name)
    assert server.payload()["fields"]["components"] == [{"id": "10000"}]
    with pytest.raises(ValidationFailed, match="Components is required"):
        await atl.jira.issues.create(issue.model_copy(update={"components": []}))


async def test_transition_by_status_name(atl: Atlassian, server: Server) -> None:
    transitions = {
        "transitions": [
            {"id": "11", "name": "Start", "to": {"name": "In Progress"}},
            {"id": "21", "name": "Finish", "to": {"name": "Done"}},
            {"id": "31", "name": "Close", "to": {"name": "Done"}},
        ]
    }
    server.queue(transitions, http.Response(204), transitions)
    taken = await atl.jira.issues.transition("SHOP-12", "done")
    assert (taken.id, taken.status) == ("21", "Done")
    assert server.payload() == {"transition": {"id": "21"}}
    with pytest.raises(
        ValidationFailed, match="Start -> In Progress, Finish -> Done"
    ) as ctx:
        await atl.jira.issues.transition("SHOP-12", "Review")
    assert ctx.value.url.endswith(KEY)
    assert server.routes == [
        ("GET", KEY + "/transitions"),
        ("POST", KEY + "/transitions"),
        ("GET", KEY + "/transitions"),
    ]


async def test_links_comments_and_web_url(atl: Atlassian, server: Server) -> None:
    link_types = [
        {"id": "1", "name": "Blocks", "inward": "is blocked by", "outward": "blocks"}
    ]
    server.queue(
        http.Response(201),
        {"issueLinkTypes": link_types},
        {
            "comments": [fixture("jira/comment")],
            "startAt": 0,
            "maxResults": 50,
            "total": 1,
        },
    )
    issues = atl.jira.issues
    await issues.link("SHOP-1", "SHOP-2", "Blocks")
    assert server.payload() == {
        "type": {"name": "Blocks"},
        "outwardIssue": {"key": "SHOP-1"},
        "inwardIssue": {"key": "SHOP-2"},
    }
    assert [t.outward for t in await issues.link_types()] == ["blocks"]
    comments = [
        comment async for comment in issues.comments("SHOP-12", newest_first=True)
    ]
    assert [comment.id for comment in comments] == ["23"]
    assert server.requests[-1].url.params["orderBy"] == "-created"
    assert server.routes == [
        ("POST", "/rest/api/3/issueLink"),
        ("GET", "/rest/api/3/issueLinkType"),
        ("GET", KEY + "/comment"),
    ]
    assert issues.web_url("SHOP-12") == "https://example.atlassian.net/browse/SHOP-12"
