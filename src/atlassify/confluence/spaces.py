from ..core.client import API
from ..core.errors import NotFound
from .models import Space


class SpacesResource:
    def __init__(self, api: API) -> None:
        self._api = api

    async def get_by_key(self, key: str) -> Space:
        path = "/wiki/api/v2/spaces"
        page = await self._api.page(path, params={"keys": key})
        for item in page["results"]:
            if item["key"].casefold() == key.casefold():
                return Space.model_validate(item)
        raise NotFound(
            f"Space {key!r} not found",
            status=404,
            method="GET",
            url=self._api.base_url + path,
            body=page,
        )
