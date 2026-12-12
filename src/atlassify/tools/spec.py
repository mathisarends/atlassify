import json
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict

from ..core import Upload

type Output = Mapping[str, Any]
type UploadResolver = Callable[[str], Awaitable[Upload]]


class ToolInput(BaseModel):
    """Reject unknown arguments so a model notices a misspelled parameter."""

    model_config = ConfigDict(extra="forbid")


class NoInput(ToolInput):
    pass


@dataclass(frozen=True, slots=True)
class Tool[T: ToolInput]:
    """One operation an agent may call, described by a JSON schema."""

    name: str
    description: str
    input: type[T]
    run: Callable[[T], Awaitable[Output]]
    read_only: bool = False

    @property
    def input_schema(self) -> dict[str, Any]:
        return self.input.model_json_schema()


@dataclass(frozen=True, slots=True)
class ToolResult:
    """What to hand back to the model. A failure also carries the exception for the host."""

    data: Output
    error: Exception | None = None

    @property
    def is_error(self) -> bool:
        return self.error is not None

    @property
    def text(self) -> str:
        return json.dumps(self.data, ensure_ascii=False, default=str)


async def take[T](items: AsyncIterator[T], limit: int) -> list[T]:
    """Collect at most ``limit`` items without fetching pages past them."""
    result: list[T] = []
    if limit <= 0:
        return result
    async for item in items:
        result.append(item)
        if len(result) >= limit:
            break
    return result


async def resolve_uploads(resolver: UploadResolver | None, names: list[str]) -> dict[str, Upload]:
    """Map each attachment name to its upload before anything is written to Atlassian."""
    if names and resolver is None:
        raise ValueError("This connection has no file source, so it cannot attach files")
    return {name: await resolver(name) for name in names} if resolver is not None else {}
