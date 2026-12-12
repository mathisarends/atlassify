from collections.abc import AsyncIterator

from ..core import API, CursorPaginator, NotFound, Page
from .models import Space

_SPACES = "/wiki/api/v2/spaces"


class SpacesResource:
    def __init__(self, api: API) -> None:
        self._api = api

    def all(self, *, limit: int = 50) -> AsyncIterator[Space]:
        """Iterate over the spaces the current user can see."""

        async def fetch(query: str | None) -> Page:
            return await self._api.page(
                _SPACES, params={"limit": limit} if query is None else query
            )

        return aiter(CursorPaginator(fetch, Space.model_validate))

    async def get_by_key(self, key: str) -> Space:
        page = await self._api.page(_SPACES, params={"keys": key})
        for item in page["results"]:
            if item["key"].casefold() == key.casefold():
                return Space.model_validate(item)
        raise NotFound(
            f"Space {key!r} not found",
            status=404,
            method="GET",
            url=self._api.base_url + _SPACES,
            body=page,
        )
