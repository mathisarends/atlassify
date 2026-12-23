import pytest

from atlassify import Atlassian, NotFound
from tests.conftest import Server

pytestmark = pytest.mark.anyio


async def test_lookup_matches_key_case_insensitively(
    atl: Atlassian, server: Server
) -> None:
    server.queue("confluence/spaces")
    space = await atl.confluence.spaces.get_by_key("docs")
    assert space.key == "DOCS"


async def test_missing_space(atl: Atlassian, server: Server) -> None:
    server.queue({"results": []})
    with pytest.raises(NotFound, match="MISSING") as error:
        await atl.confluence.spaces.get_by_key("MISSING")
    assert error.value.status == 404
    assert error.value.body == {"results": []}


async def test_all_spaces_follow_the_cursor(atl: Atlassian, server: Server) -> None:
    server.queue(
        {
            "results": [{"id": "7", "key": "DOCS", "name": "Docs"}],
            "_links": {"next": "/wiki/api/v2/spaces?cursor=next&limit=1"},
        },
        {"results": [{"id": "8", "key": "OPS", "name": "Ops"}]},
    )
    spaces = [space.key async for space in atl.confluence.spaces.all(limit=1)]
    assert spaces == ["DOCS", "OPS"]
    assert server.requests[0].url.params["limit"] == "1"
    assert server.requests[1].url.params["cursor"] == "next"
