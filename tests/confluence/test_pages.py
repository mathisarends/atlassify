import json

import httpx2 as http
import pytest

from atlassify import Atlassian, Conflict, adf
from atlassify.confluence import PageCreate, PageUpdate
from tests.conftest import Server, fixture

pytestmark = pytest.mark.anyio
SPACES = "/wiki/api/v2/spaces"
PAGES = "/wiki/api/v2/pages"
PAGE = PAGES + "/12"


async def test_space_page_read_and_write(atl: Atlassian, server: Server, body: adf.Doc) -> None:
    server.queue("confluence/spaces", "confluence/page", "confluence/page")
    confluence = atl.confluence
    space = await confluence.spaces.get_by_key("DOCS")
    assert server.requests[0].url.params["keys"] == "DOCS"
    assert space.id == "7"
    assert space.raw["type"] == "global"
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
    assert server.routes == [("GET", SPACES), ("POST", PAGES), ("GET", PAGE)]


async def test_version_increment_and_conflict(
    atl: Atlassian, server: Server, body: adf.Doc
) -> None:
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


async def test_upsert_match_and_miss(atl: Atlassian, server: Server, body: adf.Doc) -> None:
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


async def test_children_and_link_header(atl: Atlassian, server: Server) -> None:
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
