import pytest

from atlassify import AtlassianError
from atlassify.core import (
    CursorPaginator,
    OffsetPaginator,
    Page,
    TokenPaginator,
    is_json_object,
)

pytestmark = pytest.mark.anyio


async def test_paginators() -> None:
    starts: list[int] = []

    async def offset(start: int) -> Page:
        starts.append(start)
        return Page.model_validate(
            {"values": [{"v": str(start)}], "startAt": start, "isLast": start == 1}
        )

    def parse(data: object) -> str:
        assert is_json_object(data)
        return str(data["v"])

    assert [x async for x in OffsetPaginator(offset, parse, "fields")] == ["0", "1"]
    assert starts == [0, 1]

    async def token(value: str | None) -> Page:
        return Page.model_validate({"issues": [{"v": "item"}], "nextPageToken": "same"})

    with pytest.raises(AtlassianError, match="repeated"):
        _ = [x async for x in TokenPaginator(token, parse)]

    async def cursor(query: str | None) -> Page:
        if query is None:
            return Page.model_validate(
                {
                    "results": [],
                    "_links": {"next": "https://other.invalid/path?cursor=abc"},
                }
            )
        assert query == "cursor=abc"
        return Page.model_validate({"results": [{"v": "last"}]})

    assert [x async for x in CursorPaginator(cursor, parse)] == ["last"]
