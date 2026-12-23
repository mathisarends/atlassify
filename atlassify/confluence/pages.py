from collections.abc import AsyncIterator

from pydantic import ConfigDict
from pydantic.alias_generators import to_camel

from atlassify.adf import Doc
from atlassify.core import (
    API,
    Conflict,
    CursorPaginator,
    Page as PageData,
    RequestModel,
    segment,
)

from .models import Page, PageCreate, PageUpdate, SearchResult, Space
from .spaces import SpacesResource

_PAGES = "/wiki/api/v2/pages"


class _PageBody(RequestModel):
    representation: str = "atlas_doc_format"
    value: str


class _NextVersion(RequestModel):
    number: int
    message: str | None = None


class _PagePayload(RequestModel):
    model_config = ConfigDict(
        alias_generator=to_camel, validate_by_name=True, serialize_by_alias=True
    )

    title: str
    status: str
    body: _PageBody
    parent_id: str | None = None
    space_id: str | None = None
    id: str | None = None
    version: _NextVersion | None = None


class PagesResource:
    def __init__(self, api: API, spaces: SpacesResource) -> None:
        self._api = api
        self._spaces = spaces

    async def upsert(
        self, space: str | Space, title: str, body: Doc, *, parent_id: str | None = None
    ) -> Page:
        space_id = await self._space_id(space)
        match = await self.find(space_id, title)
        if match is None:
            return await self.create(
                PageCreate(
                    space_id=space_id, title=title, body=body, parent_id=parent_id
                )
            )
        number = match.version.number + 1 if match.version is not None else None
        return await self.update(
            match.id,
            PageUpdate(title=title, body=body, parent_id=parent_id, version=number),
        )

    async def _space_id(self, space: str | Space) -> str:
        if isinstance(space, Space):
            return space.id
        return space if space.isdecimal() else (await self._spaces.get_by_key(space)).id

    async def find(self, space: str | Space, title: str) -> Page | None:
        space_id = await self._space_id(space)

        async def fetch(query: str | None) -> PageData:
            return await self._api.page(
                _PAGES,
                params=query
                if query is not None
                else {"space-id": space_id, "title": title, "status": "current"},
            )

        async for match in CursorPaginator(fetch, Page.model_validate):
            if match.title == title and match.space_id in (None, space_id):
                return match
        return None

    def search(self, cql: str, *, limit: int = 25) -> AsyncIterator[SearchResult]:
        async def fetch(query: str | None) -> PageData:
            return await self._api.page(
                "/wiki/rest/api/search",
                params={"cql": cql, "limit": limit} if query is None else query,
            )

        return aiter(CursorPaginator(fetch, SearchResult.model_validate))

    def web_url(self, item: Page | SearchResult) -> str | None:
        if isinstance(item, SearchResult):
            path, fallback = item.url, None
        else:
            path, fallback = item.web_path, item.web_url
        site = self._api.site_url
        if site is None or path is None:
            return fallback
        return f"{site}/wiki{path}"

    async def create(self, page: PageCreate, *, idempotent: bool = False) -> Page:
        payload = _PagePayload(
            title=page.title,
            status=page.status,
            body=_PageBody(value=page.body.to_json_string()),
            parent_id=page.parent_id,
            space_id=page.space_id,
        )
        response = await self._api.request(
            "POST",
            _PAGES,
            json=payload.model_dump(exclude_none=True),
            idempotent=idempotent,
        )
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
        payload = _PagePayload(
            title=page.title,
            status=page.status,
            body=_PageBody(value=page.body.to_json_string()),
            parent_id=page.parent_id,
            id=page_id,
            version=_NextVersion(number=number, message=page.message),
        )
        response = await self._api.request(
            "PUT", path, json=payload.model_dump(exclude_none=True)
        )
        return Page.model_validate(response.json())

    async def get(self, page_id: str, *, body: bool = False) -> Page:
        params = {"body-format": "atlas_doc_format"} if body else None
        response = await self._api.request(
            "GET", f"{_PAGES}/{segment(page_id)}", params=params
        )
        return Page.model_validate(response.json())

    def children(self, page_id: str, *, limit: int = 50) -> AsyncIterator[Page]:
        path = f"{_PAGES}/{segment(page_id)}/children"

        async def fetch(query: str | None) -> PageData:
            return await self._api.page(
                path, params={"limit": limit} if query is None else query
            )

        return aiter(CursorPaginator(fetch, Page.model_validate))
