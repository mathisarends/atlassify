import pytest

from atlassify import Atlassian
from tests.conftest import Server

pytestmark = pytest.mark.anyio
SEARCH = "/rest/api/3/project/search"


async def test_search_follows_pages(atl: Atlassian, server: Server) -> None:
    server.queue(
        {
            "values": [{"key": "SHOP", "id": "1", "name": "Shop"}],
            "startAt": 0,
            "isLast": False,
        },
        {
            "values": [{"key": "DOCS", "id": "2", "name": "Docs"}],
            "startAt": 1,
            "isLast": True,
        },
    )
    projects = [project async for project in atl.jira.projects.search("o")]
    assert [(p.key, p.name) for p in projects] == [("SHOP", "Shop"), ("DOCS", "Docs")]
    assert server.routes == [("GET", SEARCH)] * 2
    assert dict(server.requests[1].url.params) == {
        "startAt": "1",
        "maxResults": "50",
        "query": "o",
    }


async def test_search_without_a_filter(atl: Atlassian, server: Server) -> None:
    server.queue({"values": [], "isLast": True})
    assert [project async for project in atl.jira.projects.search()] == []
    assert "query" not in server.requests[0].url.params
