from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any, override
from urllib.parse import urlsplit

from .errors import AtlassianError

type Page = dict[str, Any]
type Fetch[K] = Callable[[K], Awaitable[Page]]


class OffsetPaginator[T]:
    def __init__(self, fetch: Fetch[int], parse: Callable[[Page], T], key: str) -> None:
        self._fetch = fetch
        self._parse = parse
        self._key = key

    async def __aiter__(self) -> AsyncIterator[T]:
        start = 0
        while True:
            page = await self._fetch(start)
            items = page.get(self._key, page.get("values", []))
            for item in items:
                yield self._parse(item)
            if not items or page.get("isLast"):
                return
            next_start = page.get("startAt", start) + len(items)
            if next_start <= start:
                raise AtlassianError("Offset pagination did not advance")
            if "total" in page:
                if next_start >= page["total"]:
                    return
            elif "isLast" not in page and len(items) < page.get("maxResults", len(items) + 1):
                return
            start = next_start


class TokenPaginator[T]:
    def __init__(
        self, fetch: Fetch[str | None], parse: Callable[[Page], T], key: str = "issues"
    ) -> None:
        self._fetch = fetch
        self._parse = parse
        self._key = key

    def next_token(self, page: Page) -> str | None:
        token = page.get("nextPageToken")
        return token if isinstance(token, str) and not page.get("isLast") else None

    async def __aiter__(self) -> AsyncIterator[T]:
        token = None
        seen: set[str] = set()
        while True:
            page = await self._fetch(token)
            for item in page[self._key]:
                yield self._parse(item)
            token = self.next_token(page)
            if token is None or token == "":
                return
            if token in seen:
                raise AtlassianError("Pagination returned a repeated token")
            seen.add(token)


class CursorPaginator[T](TokenPaginator[T]):
    """Follow a Confluence next link, preserving the configured host and resource path."""

    def __init__(
        self, fetch: Fetch[str | None], parse: Callable[[Page], T], key: str = "results"
    ) -> None:
        super().__init__(fetch, parse, key)

    @override
    def next_token(self, page: Page) -> str | None:
        link = page.get("_links", {}).get("next")
        return urlsplit(link).query if isinstance(link, str) else None
