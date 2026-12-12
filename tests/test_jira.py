import re

import anyio
import httpx2 as http
import pytest
from pydantic import ValidationError

from atlassify import ValidationFailed, adf
from atlassify.jira import CustomFieldFingerprint, Dedupe, IssueCreate, IssueUpdate
from tests.conftest import fixture

pytestmark = pytest.mark.anyio
ISSUE = "/rest/api/3/issue"
META = ISSUE + "/createmeta/SHOP/issuetypes"
KEY = ISSUE + "/SHOP-12"
SEARCH = "/rest/api/3/search/jql"


@pytest.fixture
def ticket():
    return IssueCreate(
        project="SHOP",
        issue_type="Bug",
        summary="Coupon",
        description=adf.doc(adf.p("Checkout")),
        assignee_account_id="abc",
        parent="SHOP-1",
        priority="Highest",
        labels=["ux"],
        custom_fields={"Severity": "High", "Areas": ["Cart", "Login"]},
    )


async def test_string_field_and_rich_custom_value(atl, server, ticket):
    server.queue("jira/issue", http.Response(204), "jira/issue", "jira/fields")
    jira = atl.jira
    await jira.issues.get("SHOP-12", fields="summary")
    assert server.requests[0].url.params["fields"] == "summary"
    await jira.issues.update(
        "SHOP-12", IssueUpdate(custom_fields={"customfield_10050": ticket.description})
    )
    assert server.payload()["fields"]["customfield_10050"] == ticket.description.model_dump()
    with pytest.raises(ValidationFailed) as ctx:
        await jira.issues.update("SHOP-12", IssueUpdate(custom_fields={"Severity": "Unknown"}))
    assert ctx.value.method == "PUT" and ctx.value.url.endswith(KEY)


async def test_create_and_cache(atl, server, ticket):
    server.queue("jira/types", "jira/fields", "jira/created", "jira/created")
    for _ in range(2):
        ref = await atl.jira.issues.create(ticket)
        assert (ref.key, ref.id, ref.url) == ("SHOP-12", "10011", fixture("jira/created")["self"])
    assert server.routes == [("GET", META), ("GET", META + "/1"), ("POST", ISSUE), ("POST", ISSUE)]
    assert dict(server.requests[0].url.params) == {"startAt": "0", "maxResults": "50"}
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


async def test_meta_offset_and_expiry(atl, server, ticket, monkeypatch):
    now = [0]
    monkeypatch.setattr("atlassify.jira.cache.monotonic", lambda: now[0])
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
    now[0] += 301
    await atl.jira.issues.create(ticket)
    assert server.requests[1].url.params["startAt"] == "1"
    assert server.routes.count(("GET", META)) == 3
    assert server.routes.count(("GET", META + "/1")) == 2


@pytest.mark.parametrize(
    ("custom", "message"),
    [
        ({}, "Severity is required"),
        ({"Severity": "Unknown"}, "not allowed"),
        ({"Missing": "High"}, "Unknown or ambiguous"),
        ({"customfield_10042": "Low", "Severity": "High"}, "Duplicate field"),
    ],
)
async def test_local_validation(atl, server, ticket, custom, message):
    server.queue("jira/fields")
    data = ticket.model_copy(update={"issue_type": "1", "custom_fields": custom})
    with pytest.raises(ValidationFailed, match=message) as ctx:
        await atl.jira.issues.create(data)
    assert ctx.value.field_errors and ctx.value.status == 400
    assert server.routes == [("GET", META + "/1")]


async def test_unknown_type_and_strict_models(atl, server, ticket):
    server.queue({"issueTypes": []})
    with pytest.raises(ValidationFailed, match="Bug"):
        await atl.jira.issues.create(ticket)
    with pytest.raises(ValidationError):
        IssueCreate.model_validate({**ticket.model_dump(), "typo": 1})


async def test_ensure_concurrent(atl, server, ticket):
    server.queue({"issues": []}, "jira/types", "jira/fields", "jira/created")
    dedupe = Dedupe("checkout/hidden")
    results = []

    async def ensure():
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
    assert server.payload()["fields"]["labels"] == ["ux", fp] and ticket.labels == ["ux"]


async def test_existing_comment_and_skip(atl, server, ticket):
    server.queue("jira/search", "jira/comment", "jira/search")
    for action in ("comment", "skip"):
        result = await atl.jira.issues.ensure(ticket, dedupe=Dedupe("key", on_duplicate=action))
        assert not result.created and result.issue.key == "SHOP-12"
    assert server.routes == [("GET", SEARCH), ("POST", KEY + "/comment"), ("GET", SEARCH)]
    assert server.payload(1) == {"body": ticket.description.model_dump()}


async def test_custom_field_fingerprint(atl, server, ticket):
    dedupe = Dedupe("key", strategy=CustomFieldFingerprint("Fingerprint"))
    server.queue("jira/types", "jira/fields", "jira/search", "jira/created")
    result = await atl.jira.issues.ensure(ticket, dedupe=dedupe)
    assert result.created
    assert "cf[10045] ~" in server.requests[2].url.params["jql"]
    fields = server.payload()["fields"]
    assert fields["labels"] == ["ux"] and fields["customfield_10045"] == dedupe.fingerprint
    other = Dedupe("another", strategy=CustomFieldFingerprint("customfield_10045"))
    hit = fixture("jira/search")
    hit["issues"][0]["fields"]["customfield_10045"] = other.fingerprint
    server.queue(hit)
    assert not (await atl.jira.issues.ensure(ticket, dedupe=other)).created


async def test_read_update_and_links(atl, server):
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
    assert issue.raw["expand"] == "names" and issue.fields.raw["customfield_10042"] == {
        "value": "High"
    }
    assert issue.fields.assignee.account_id == "abc" and isinstance(
        issue.fields.description, adf.Doc
    )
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


async def test_search_is_lazy(atl, server):
    server.queue({"issues": [fixture("jira/issue")], "nextPageToken": "a+b"}, "jira/search")
    issues = atl.jira.issues.search("project = SHOP", max_results=1)
    assert not server.requests
    assert [i.key async for i in issues] == ["SHOP-12", "SHOP-12"]
    assert server.requests[-1].url.params["nextPageToken"] == "a+b"
    assert server.requests[-1].url.params["jql"] == "project = SHOP"


async def test_upload_and_retry(atl, server, attachment):
    server.queue(http.Response(429, headers={"Retry-After": "0"}), "jira/attachments")
    uploaded = await atl.jira.attachments.upload("SHOP-12", [attachment, attachment])
    assert uploaded[0].filename == "log.txt"
    assert server.routes == [("POST", KEY + "/attachments")] * 2
    for request in server.requests:
        assert request.headers["X-Atlassian-Token"] == "no-check"
        assert request.headers["Content-Type"].startswith("multipart/form-data")
        assert request.content.count(b'name="file"; filename="log.txt"') == 2
        assert request.content.count(b"hello") == 2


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
async def test_endpoint_errors(atl, server, ticket, attachment, operation, method, path):
    jira = atl.jira
    if operation == "create":
        server.queue("jira/types", "jira/fields")
    server.queue(http.Response(400, json=fixture("jira/error")))
    calls = {
        "create": lambda: jira.issues.create(ticket),
        "get": lambda: jira.issues.get("SHOP-12"),
        "update": lambda: jira.issues.update("SHOP-12", IssueUpdate(summary="new")),
        "search": lambda: anext(jira.issues.search("a")),
        "comment": lambda: jira.issues.add_comment("SHOP-12", ticket.description),
        "link": lambda: jira.issues.add_remote_link("SHOP-12", "url", "title"),
        "attachments": lambda: jira.attachments.upload("SHOP-12", [attachment]),
        "types": lambda: anext(jira.meta.issue_types("SHOP")),
        "fields": lambda: anext(jira.meta.fields("SHOP", "1")),
    }
    with pytest.raises(ValidationFailed) as ctx:
        await calls[operation]()
    assert server.routes[-1] == (method, path)
    assert ctx.value.field_errors["summary"] == "Must provide a summary"
