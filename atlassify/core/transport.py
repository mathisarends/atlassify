from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

import httpx2

from .errors import InvalidArgument


class Transport(Protocol):
    async def send(self, request: httpx2.Request) -> httpx2.Response:
        """Send one signed request and return the response regardless of HTTP status."""
        ...


_DEFAULT_TIMEOUT = httpx2.Timeout(30, connect=10)
UPLOAD_TIMEOUT = httpx2.Timeout(300, connect=10)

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
        if client is None:
            client = httpx2.AsyncClient(http2=True, timeout=_DEFAULT_TIMEOUT)
        self.client = client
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


@dataclass(frozen=True, slots=True)
class Connection:
    transport: Transport
    owned: HttpxTransport | None = None

    async def aclose(self) -> None:
        if self.owned is not None:
            await self.owned.aclose()


def connect(
    transport: Transport | None, http_client: httpx2.AsyncClient | None
) -> Connection:
    if transport is None:
        owned = HttpxTransport(http_client)
        return Connection(owned, owned)
    if http_client is not None:
        raise InvalidArgument("Pass either transport or http_client")
    return Connection(transport)
