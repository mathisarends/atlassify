from collections.abc import AsyncIterator
from typing import Any

from ..adf import Doc
from ..core.client import API, segment
from ..core.errors import Conflict
from ..core.pagination import CursorPaginator
from ..core.pagination import Page as PageData
from .models import Page, PageCreate, PageUpdate, Space
from .spaces import SpacesResource

_PAGES = "/wiki/api/v2/pages"


def _payload(page: PageCreate | PageUpdate) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": page.title,
        "status": page.status,
        "body": {"representation": "atlas_doc_format", "value": page.body.to_json_string()},
    }
    if page.parent_id is not None:
        payload["parentId"] = page.parent_id
    if isinstance(page, PageCreate):
        payload["spaceId"] = page.space_id
    return payload


class PagesResource:
    def __init__(self, api: API, spaces: SpacesResource) -> None:
        self._api = api
        self._spaces = spaces

    async def create(self, page: PageCreate, *, idempotent: bool = False) -> Page:
        response = await self._api.request(
            "POST", _PAGES, json=_payload(page), idempotent=idempotent
        )
        return Page.model_validate(response.json())

    async def get(self, page_id: str, *, body: bool = False) -> Page:
        params = {"body-format": "atlas_doc_format"} if body else None
        response = await self._api.request("GET", f"{_PAGES}/{segment(page_id)}", params=params)
        return Page.model_validate(response.json())

    async def update(self, page_id: str, page: PageUpdate) -> Page:
        number = page.version
        path = f"{_PAGES}/{segment(page_id)}"
        if number is None:
            current = await self.get(page_id)
            if current.version is None:
                raise Conflict(
                    "Missing current page version",
                    status=409,
                    method="PUT",
                    url=self._api.base_url + path,
                    body=current.raw,
                )
            number = current.version.number + 1
        version: dict[str, str | int] = {"number": number}
        if page.message is not None:
            version["message"] = page.message
        payload = {**_payload(page), "id": page_id, "version": version}
        response = await self._api.request("PUT", path, json=payload)
        return Page.model_validate(response.json())

    def children(self, page_id: str, *, limit: int = 50) -> AsyncIterator[Page]:
        path = f"{_PAGES}/{segment(page_id)}/children"

        async def fetch(query: str | None) -> PageData:
            return await self._api.page(path, params={"limit": limit} if query is None else query)

        return aiter(CursorPaginator(fetch, Page.model_validate))

    async def upsert(
        self, space: str | Space, title: str, body: Doc, *, parent_id: str | None = None
    ) -> Page:
        """Accept a Space, a numeric space ID, or a space key."""
        if isinstance(space, Space):
            space_id = space.id
        elif space.isdecimal():
            space_id = space
        else:
            space_id = (await self._spaces.get_by_key(space)).id

        async def fetch(query: str | None) -> PageData:
            return await self._api.page(
                _PAGES,
                params=query
                if query is not None
                else {"space-id": space_id, "title": title, "status": "current"},
            )

        async for match in CursorPaginator(fetch, Page.model_validate):
            if match.title == title and match.space_id in (None, space_id):
                number = match.version.number + 1 if match.version is not None else None
                return await self.update(
                    match.id,
                    PageUpdate(title=title, body=body, parent_id=parent_id, version=number),
                )
        return await self.create(
            PageCreate(space_id=space_id, title=title, body=body, parent_id=parent_id)
        )
