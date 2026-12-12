from collections.abc import Awaitable, Callable
from typing import Protocol

import httpx2


class Transport(Protocol):
    async def send(self, request: httpx2.Request) -> httpx2.Response:
        """Send one signed request and return the response regardless of HTTP status."""
        ...


type RequestHook = Callable[[httpx2.Request], Awaitable[None]]
type ResponseHook = Callable[[httpx2.Response], Awaitable[None]]


class HttpxTransport:
    def __init__(
        self,
        client: httpx2.AsyncClient | None = None,
        *,
        on_request: RequestHook | None = None,
        on_response: ResponseHook | None = None,
    ) -> None:
        self._owns_client = client is None
        self.client = client if client is not None else httpx2.AsyncClient(http2=True)
        self._on_request = on_request
        self._on_response = on_response

    async def send(self, request: httpx2.Request) -> httpx2.Response:
        if self._on_request:
            await self._on_request(request)
        response = await self.client.send(request, auth=None, follow_redirects=False)
        if self._on_response:
            await self._on_response(response)
        return response

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()
