from collections.abc import AsyncIterator

from ..core import API, OffsetPaginator, Page
from .models import Project


class ProjectsResource:
    def __init__(self, api: API) -> None:
        self._api = api

    def search(self, query: str | None = None) -> AsyncIterator[Project]:
        """Iterate over the projects the current user can see, filtered by key or name."""

        async def fetch(start: int) -> Page:
            params: dict[str, str | int] = {"startAt": start, "maxResults": 50}
            if query is not None:
                params["query"] = query
            return await self._api.page("/rest/api/3/project/search", params=params)

        return aiter(OffsetPaginator(fetch, Project.model_validate, "values"))
