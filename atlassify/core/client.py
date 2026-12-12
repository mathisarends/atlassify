from collections.abc import Mapping, Sequence
from pathlib import Path
from types import TracebackType
from typing import Any, Self
from urllib.parse import quote

import httpx2

from .auth import AuthStrategy, Product, site_origin
from .errors import response_error, scope_mismatch
from .multipart import Upload, multipart
from .retry import RetryPolicy
from .transport import UPLOAD_TIMEOUT, HttpxTransport, Transport

type Params = Mapping[str, str | int] | str
type Files = Sequence[str | Path | Upload]


def segment(value: str) -> str:
    if value in ("", ".", ".."):
        raise ValueError("Expected a non-empty path identifier")
    return quote(value, safe="")


class Client:
    def __init__(
        self,
        *,
        auth: AuthStrategy,
        site: str | None = None,
        transport: Transport | None = None,
        http_client: httpx2.AsyncClient | None = None,
        retry: RetryPolicy = RetryPolicy(),
    ) -> None:
        if transport is not None and http_client is not None:
            raise ValueError("Pass either transport or http_client")
        self._owned: HttpxTransport | None = None
        if transport is None:
            self._owned = HttpxTransport(http_client)
            transport = self._owned
        self.transport: Transport = transport
        self.auth = auth
        self.site = site
        self.retry = retry

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owned is not None:
            await self._owned.aclose()


class API:
    def __init__(self, client: Client, product: Product) -> None:
        self.client = client
        self.base_url = client.auth.base_url(product, client.site)
        self.site_url = site_origin(client.site)

    async def page(self, path: str, *, params: Params | None = None) -> dict[str, Any]:
        response = await self.request("GET", path, params=params)
        data: dict[str, Any] = response.json()
        if "next" in response.links:
            data.setdefault("_links", {}).setdefault("next", response.links["next"]["url"])
        return data

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: Params | None = None,
        json: object = None,
        files: Files | None = None,
        token: str = "no-check",
        data: Mapping[str, str] | None = None,
        idempotent: bool | None = None,
        redirect: bool = False,
    ) -> httpx2.Response:
        """Send a signed request. With redirect, return a 3xx answer instead of raising."""
        url = self.base_url + path
        headers = {"Accept": "application/json"}
        if files is None:
            request = httpx2.Request(
                method, url, params=params, headers=headers, json=json, data=data
            )
        else:
            stream = await multipart(files, data)
            # A request built from a stream gets no default headers, so Host is set here.
            headers |= {
                "Host": httpx2.URL(url).netloc.decode("ascii"),
                "X-Atlassian-Token": token,
                "Content-Type": stream.content_type,
                "Content-Length": str(stream.content_length),
            }
            request = httpx2.Request(
                method,
                url,
                params=params,
                headers=headers,
                stream=stream,
                extensions={"timeout": UPLOAD_TIMEOUT.as_dict()},
            )
        auth, transport = self.client.auth, self.client.transport
        await auth.sign(request, transport)
        response = await self.client.retry.send(transport, request, idempotent=idempotent)
        if (
            response.status_code == 401
            and not scope_mismatch(response)
            and await auth.on_unauthorized(request, transport)
        ):
            response = await self.client.retry.send(transport, request, idempotent=idempotent)
        if response.is_success or (redirect and response.has_redirect_location):
            return response
        raise response_error(request, response)
