import json
from typing import Any

import pytest

from atlassify.tools import Toolkit
from tests.conftest import Server, fixture

pytestmark = pytest.mark.anyio
PAGES = "/wiki/api/v2/pages"
UPLOAD = "/wiki/rest/api/content/12/child/attachment"
LINKS = {"_links": {"webui": "/spaces/DOCS/pages/12/Report"}}
URL = "https://example.atlassian.net/wiki/spaces/DOCS/pages/12/Report"


def media(document: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        block["content"][0]["attrs"]
        for block in document["content"]
        if block["type"] == "mediaSingle"
    ]


async def test_upsert_page_shows_referenced_attachments(kit: Toolkit, server: Server) -> None:
    page = {**fixture("confluence/page"), **LINKS}
    attached = [
        {"id": "att1", "title": "shot.png", "extensions": {"fileId": "file-1"}},
        {"id": "att2", "title": "run.mp4", "extensions": {"fileId": "file-2"}},
    ]
    server.queue(
        "confluence/spaces",
        {"results": []},
        page,
        {"results": attached},
        {**page, "version": {"number": 5}},
    )
    arguments = {
        "space": "DOCS",
        "title": "Report",
        "body": "# Run\n\n![Cart](shot.png)\n\n![Recording](run.mp4)",
        "parent_id": "9",
        "attachments": ["shot.png", "run.mp4"],
    }
    result = await kit.call("confluence_upsert_page", arguments)
    assert result.data == {
        "id": "12",
        "title": "Report",
        "version": 5,
        "url": URL,
        "attachments": ["shot.png", "run.mp4"],
    }
    assert server.routes == [
        ("GET", "/wiki/api/v2/spaces"),
        ("GET", PAGES),
        ("POST", PAGES),
        ("PUT", UPLOAD),
        ("PUT", PAGES + "/12"),
    ]
    assert media(json.loads(server.payload(2)["body"]["value"])) == []
    update = server.payload()
    assert (update["version"], update["parentId"]) == ({"number": 5}, "9")
    assert media(json.loads(update["body"]["value"])) == [
        {"type": "file", "id": "file-1", "collection": "contentId-12", "alt": "shot.png"},
        {"type": "file", "id": "file-2", "collection": "contentId-12", "alt": "run.mp4"},
    ]


async def test_upsert_page_without_files_writes_once(kit: Toolkit, server: Server) -> None:
    server.queue({"results": [fixture("confluence/page")]}, "confluence/page")
    result = await kit.call(
        "confluence_upsert_page", {"space": "7", "title": "Report", "body": "x"}
    )
    assert result.data["version"] == 4
    assert result.data["attachments"] == []
    assert server.routes == [("GET", PAGES), ("PUT", PAGES + "/12")]


async def test_search_builds_escaped_cql(kit: Toolkit, server: Server) -> None:
    hit = {
        "title": "Report",
        "excerpt": "Checkout",
        "url": "/spaces/DOCS/pages/12/Report",
        "content": {"id": "12"},
    }
    server.queue({"results": [hit, hit]})
    arguments = {"query": 'the "cart"', "space": "DOCS", "limit": 1}
    result = await kit.call("confluence_search_pages", arguments)
    assert result.data == {
        "pages": [{"id": "12", "title": "Report", "excerpt": "Checkout", "url": URL}]
    }
    assert server.requests[0].url.params["cql"] == (
        'type = page AND text ~ "the \\"cart\\"" AND space = "DOCS"'
    )


async def test_read_tools(kit: Toolkit, server: Server) -> None:
    server.queue("confluence/spaces", {**fixture("confluence/page"), **LINKS})
    spaces = await kit.call("confluence_list_spaces")
    assert spaces.data == {"spaces": [{"key": "DOCS", "name": "Documentation", "id": "7"}]}
    page = await kit.call("confluence_get_page", {"page_id": "12"})
    assert page.data == {
        "id": "12",
        "title": "Report",
        "version": 4,
        "url": URL,
        "body": "Checkout",
    }
    assert server.requests[1].url.params["body-format"] == "atlas_doc_format"
