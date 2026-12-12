import json

import httpx2 as http
import pytest

from atlassify import Conflict, NotFound, PermissionDenied, adf
from atlassify.confluence import PageCreate, PageUpdate
from tests.conftest import fixture

pytestmark = pytest.mark.anyio
SPACES = "/wiki/api/v2/spaces"
PAGES = "/wiki/api/v2/pages"
PAGE = PAGES + "/12"
UPLOAD = "/wiki/rest/api/content/12/child/attachment"


@pytest.fixture
def body():
    return adf.doc(adf.p("Checkout"))


async def test_empty_and_extended_adf(atl, server):
    extended = {"type": "doc", "version": 1, "content": [{"type": "mediaSingle", "content": []}]}
    server.queue(
        {"id": "1", "title": "A", "body": {"atlas_doc_format": None}},
        {"id": "2", "title": "B", "body": {"atlas_doc_format": {"value": json.dumps(extended)}}},
    )
    assert (await atl.confluence.pages.get("1")).body is None
    assert (await atl.confluence.pages.get("2", body=True)).body == extended


async def test_space_page_read_and_write(atl, server, body):
    server.queue("confluence/spaces", "confluence/page", "confluence/page", {"results": []})
    confluence = atl.confluence
    space = await confluence.spaces.get_by_key("DOCS")
    assert server.requests[0].url.params["keys"] == "DOCS"
    assert space.id == "7" and space.raw["type"] == "global"
    page = await confluence.pages.create(
        PageCreate(space_id=space.id, title="Report", body=body, parent_id="1")
    )
    payload = server.payload()
    assert payload == {
        "title": "Report",
        "spaceId": "7",
        "status": "current",
        "parentId": "1",
        "body": {"representation": "atlas_doc_format", "value": body.to_json_string()},
    }
    page = await confluence.pages.get(page.id, body=True)
    assert page.body == body
    assert server.requests[2].url.params["body-format"] == "atlas_doc_format"
    with pytest.raises(NotFound):
        await confluence.spaces.get_by_key("MISSING")
    assert server.routes == [("GET", SPACES), ("POST", PAGES), ("GET", PAGE), ("GET", SPACES)]


async def test_version_increment_and_conflict(atl, server, body):
    server.queue(
        "confluence/page", "confluence/page", http.Response(409, json={"message": "stale"})
    )
    await atl.confluence.pages.update("12", PageUpdate(title="Revised", body=body, message="Daily"))
    assert server.payload()["version"] == {"number": 5, "message": "Daily"}
    assert server.payload()["id"] == "12"
    assert json.loads(server.payload()["body"]["value"]) == body.model_dump()
    with pytest.raises(Conflict, match="stale"):
        await atl.confluence.pages.update("12", PageUpdate(title="Revised", body=body, version=8))
    assert server.payload()["version"] == {"number": 8}
    assert server.routes == [("GET", PAGE), ("PUT", PAGE), ("PUT", PAGE)]


async def test_upsert_match_and_miss(atl, server, body):
    server.queue(
        "confluence/spaces",
        {"results": []},
        "confluence/page",
        {"results": [fixture("confluence/page")]},
        "confluence/page",
    )
    pages = atl.confluence.pages
    await pages.upsert("DOCS", "Report", body, parent_id="9")
    assert dict(server.requests[1].url.params) == {
        "space-id": "7",
        "title": "Report",
        "status": "current",
    }
    assert server.payload()["parentId"] == "9"
    await pages.upsert("7", "Report", body)
    assert server.payload()["version"] == {"number": 5}
    assert server.routes == [
        ("GET", SPACES),
        ("GET", PAGES),
        ("POST", PAGES),
        ("GET", PAGES),
        ("PUT", PAGE),
    ]


async def test_children_and_link_header(atl, server):
    server.queue(
        "confluence/children",
        http.Response(
            200,
            json={"results": []},
            headers={"Link": '<https://foreign.invalid/other?cursor=end>; rel="next"'},
        ),
        {"results": [{"id": "14", "title": "More"}]},
    )
    assert [page.id async for page in atl.confluence.pages.children("12", limit=1)] == ["13", "14"]
    assert server.routes == [("GET", PAGE + "/children")] * 3
    assert server.requests[0].url.params["limit"] == "1"
    assert server.requests[1].url.params["cursor"] == "x+y"
    assert server.requests[2].url.params["cursor"] == "end"


async def test_attachments(atl, server, attachment):
    server.queue("confluence/attachments")
    results = await atl.confluence.attachments.upload("12", [attachment])
    assert results[0].id == "att333"
    assert server.routes == [("POST", UPLOAD)]
    request = server.requests[0]
    assert request.headers["X-Atlassian-Token"] == "nocheck"
    assert b'name="file"; filename="log.txt"' in request.content
    assert b'name="minorEdit"' in request.content and b"hello" in request.content


@pytest.mark.parametrize(
    ("op", "method", "path"),
    [
        ("spaces", "GET", SPACES),
        ("create", "POST", PAGES),
        ("get", "GET", PAGE),
        ("update", "PUT", PAGE),
        ("children", "GET", PAGE + "/children"),
        ("upload", "POST", UPLOAD),
        ("upsert", "GET", PAGES),
    ],
)
async def test_endpoint_errors(atl, server, op, method, path, body, attachment):
    conf = atl.confluence
    server.queue(http.Response(403, json=fixture("confluence/error")))
    calls = {
        "spaces": lambda: conf.spaces.get_by_key("DENIED"),
        "get": lambda: conf.pages.get("12"),
        "create": lambda: conf.pages.create(PageCreate(space_id="7", title="Page", body=body)),
        "update": lambda: conf.pages.update("12", PageUpdate(title="Page", body=body, version=5)),
        "children": lambda: anext(conf.pages.children("12")),
        "upload": lambda: conf.attachments.upload("12", [attachment]),
        "upsert": lambda: conf.pages.upsert("7", "Report", body),
    }
    with pytest.raises(PermissionDenied, match="Access denied") as ctx:
        await calls[op]()
    assert ctx.value.body == fixture("confluence/error")
    assert server.routes == [(method, path)]
