from collections.abc import AsyncIterator
from datetime import date

import pytest
from pydantic import ValidationError

from atlassify import Upload
from atlassify.tools import NoInput, Tool, ToolResult
from atlassify.tools.spec import resolve_uploads, take

pytestmark = pytest.mark.anyio


async def test_tool_schema_rejects_unknown_arguments() -> None:
    async def run(args: NoInput) -> dict[str, bool]:
        return {"ok": True}

    tool = Tool("noop", "Do nothing.", NoInput, run)
    assert tool.input_schema["additionalProperties"] is False
    assert not tool.read_only
    assert await tool.run(tool.input()) == {"ok": True}
    with pytest.raises(ValidationError):
        tool.input.model_validate({"typo": 1})


def test_result_text_is_json() -> None:
    result = ToolResult({"due": date(2026, 12, 31), "name": "Größe"})
    assert result.text == '{"due": "2026-12-31", "name": "Größe"}'
    assert not result.is_error
    assert ToolResult({}, ValueError("bad")).is_error


@pytest.mark.parametrize(("limit", "fetched"), [(2, 2), (0, 0), (9, 3)])
async def test_take_stops_at_the_limit(limit: int, fetched: int) -> None:
    yielded: list[int] = []

    async def numbers() -> AsyncIterator[int]:
        for number in range(3):
            yielded.append(number)
            yield number

    assert await take(numbers(), limit) == list(range(fetched))
    assert yielded == list(range(fetched))


async def test_uploads_resolve_before_any_write() -> None:
    async def resolver(name: str) -> Upload:
        return Upload(name, b"data")

    assert await resolve_uploads(None, []) == {}
    assert await resolve_uploads(resolver, ["a.png"]) == {"a.png": Upload("a.png", b"data")}
    with pytest.raises(ValueError, match="no file source"):
        await resolve_uploads(None, ["a.png"])
