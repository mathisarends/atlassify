from collections.abc import AsyncIterator, Awaitable, Callable
from typing import override
from urllib.parse import urlsplit

from pydantic import Field

from .errors import AtlassianError
from .models import ResponseModel


class PageLinks(ResponseModel):
    next: str | None = None


class Page(ResponseModel):
    start_at: int | None = None
    max_results: int | None = None
    total: int | None = None
    is_last: bool | None = None
    next_page_token: str | None = None
    links: PageLinks = Field(default_factory=PageLinks, alias="_links")

    def ends_before(self, start: int, *, count: int) -> bool:
        if self.total is not None:
            return start >= self.total
        if "is_last" in self.model_fields_set:
            return False
        return self.max_results is None or count < self.max_results


type Fetch[K] = Callable[[K], Awaitable[Page]]


class OffsetPaginator[T]:
    def __init__(
        self, fetch: Fetch[int], parse: Callable[[object], T], key: str
    ) -> None:
        self._fetch = fetch
        self._parse = parse
        self._key = key

    async def __aiter__(self) -> AsyncIterator[T]:
        start = 0
        while True:
            page = await self._fetch(start)
            items = page.raw.get(self._key, page.raw.get("values", []))
            for item in items:
                yield self._parse(item)
            if not items or page.is_last is True:
                return
            served_from = page.start_at if page.start_at is not None else start
            next_start = served_from + len(items)
            if next_start <= start:
                raise AtlassianError("Offset pagination did not advance")
            if page.ends_before(next_start, count=len(items)):
                return
            start = next_start


class TokenPaginator[T]:
    def __init__(
        self,
        fetch: Fetch[str | None],
        parse: Callable[[object], T],
        key: str = "issues",
    ) -> None:
        self._fetch = fetch
        self._parse = parse
        self._key = key

    def next_token(self, page: Page) -> str | None:
        return None if page.is_last is True else page.next_page_token

    async def __aiter__(self) -> AsyncIterator[T]:
        token = None
        seen: set[str] = set()
        while True:
            page = await self._fetch(token)
            for item in page.raw[self._key]:
                yield self._parse(item)
            token = self.next_token(page)
            if token is None or token == "":
                return
            if token in seen:
                raise AtlassianError("Pagination returned a repeated token")
            seen.add(token)


class CursorPaginator[T](TokenPaginator[T]):
    def __init__(
        self,
        fetch: Fetch[str | None],
        parse: Callable[[object], T],
        key: str = "results",
    ) -> None:
        super().__init__(fetch, parse, key)

    @override
    def next_token(self, page: Page) -> str | None:
        link = page.links.next
        return urlsplit(link).query if link is not None else None
