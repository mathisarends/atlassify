import pytest

from atlassify import Atlassian, NotFound
from tests.conftest import Server

pytestmark = pytest.mark.anyio


async def test_lookup_matches_key_case_insensitively(atl: Atlassian, server: Server) -> None:
    server.queue("confluence/spaces")
    space = await atl.confluence.spaces.get_by_key("docs")
    assert space.key == "DOCS"


async def test_missing_space(atl: Atlassian, server: Server) -> None:
    server.queue({"results": []})
    with pytest.raises(NotFound, match="MISSING") as error:
        await atl.confluence.spaces.get_by_key("MISSING")
    assert error.value.status == 404
    assert error.value.body == {"results": []}
