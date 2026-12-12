import pytest

from atlassify import AtlassianError
from atlassify.core import CursorPaginator, OffsetPaginator, Page, TokenPaginator

pytestmark = pytest.mark.anyio


async def test_paginators() -> None:
    starts: list[int] = []

    async def offset(start: int) -> Page:
        starts.append(start)
        return {"values": [{"v": str(start)}], "startAt": start, "isLast": start == 1}

    def parse(data: Page) -> str:
        return str(data["v"])

    assert [x async for x in OffsetPaginator(offset, parse, "fields")] == ["0", "1"]
    assert starts == [0, 1]

    async def token(value: str | None) -> Page:
        return {"issues": [{"v": "item"}], "nextPageToken": "same"}

    with pytest.raises(AtlassianError, match="repeated"):
        _ = [x async for x in TokenPaginator(token, parse)]

    async def cursor(query: str | None) -> Page:
        if query is None:
            return {"results": [], "_links": {"next": "https://other.invalid/path?cursor=abc"}}
        assert query == "cursor=abc"
        return {"results": [{"v": "last"}]}

    assert [x async for x in CursorPaginator(cursor, parse)] == ["last"]
