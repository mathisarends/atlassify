import json

import pytest

from atlassify import Atlassian
from tests.conftest import Server

pytestmark = pytest.mark.anyio


async def test_empty_and_extended_adf(atl: Atlassian, server: Server) -> None:
    extended: dict[str, object] = {
        "type": "doc",
        "version": 1,
        "content": [{"type": "mediaSingle", "content": []}],
    }
    server.queue(
        {"id": "1", "title": "A", "body": {"atlas_doc_format": None}},
        {
            "id": "2",
            "title": "B",
            "body": {"atlas_doc_format": {"value": json.dumps(extended)}},
        },
    )
    assert (await atl.confluence.pages.get("1")).body is None
    assert (await atl.confluence.pages.get("2", body=True)).body == extended


async def test_web_url_from_response_links(atl: Atlassian, server: Server) -> None:
    links = {
        "base": "https://example.atlassian.net/wiki",
        "webui": "/spaces/DOCS/pages/1/A",
    }
    server.queue({"id": "1", "title": "A", "_links": links}, {"id": "2", "title": "B"})
    page = await atl.confluence.pages.get("1")
    assert page.web_url == "https://example.atlassian.net/wiki/spaces/DOCS/pages/1/A"
    assert (await atl.confluence.pages.get("2")).web_url is None
