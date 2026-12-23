from collections.abc import Mapping, Sequence
from pathlib import Path
from types import TracebackType
from typing import Self
from urllib.parse import quote

import httpx2

from .auth import AuthStrategy, Product, site_origin
from .errors import InvalidArgument, response_error, scope_mismatch
from .multipart import MultipartStream, Upload, multipart
from .pagination import Page
from .retry import RetryPolicy
from .transport import UPLOAD_TIMEOUT, Transport, connect

type Params = Mapping[str, str | int] | str
type Files = Sequence[str | Path | Upload]


def segment(value: str) -> str:
    if value in ("", ".", ".."):
        raise InvalidArgument("Expected a non-empty path identifier")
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
        self._connection = connect(transport, http_client)
        self.transport = self._connection.transport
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
        await self._connection.aclose()

    async def send(
        self, request: httpx2.Request, *, idempotent: bool | None = None
    ) -> httpx2.Response:
        await self.auth.sign(request, self.transport)
        response = await self.retry.send(self.transport, request, idempotent=idempotent)
        if (
            response.status_code == 401
            and not scope_mismatch(response)
            and await self.auth.on_unauthorized(request, self.transport)
        ):
            return await self.retry.send(self.transport, request, idempotent=idempotent)
        return response


class API:
    def __init__(self, client: Client, product: Product) -> None:
        self.client = client
        self.base_url = client.auth.base_url(product, client.site)
        self.site_url = site_origin(client.site)

    async def page(self, path: str, *, params: Params | None = None) -> Page:
        response = await self.request("GET", path, params=params)
        data = response.json()
        if "next" in response.links:
            data.setdefault("_links", {}).setdefault(
                "next", response.links["next"]["url"]
            )
        return Page.model_validate(data)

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
        url = self.base_url + path
        headers = httpx2.Headers({"Accept": "application/json"})
        if files is None:
            request = httpx2.Request(
                method, url, params=params, headers=headers, json=json, data=data
            )
        else:
            stream = await multipart(files, data)
            headers.update(_headers_missing_from_streams(url, stream))
            headers["X-Atlassian-Token"] = token
            request = httpx2.Request(
                method,
                url,
                params=params,
                headers=headers,
                stream=stream,
                extensions={"timeout": UPLOAD_TIMEOUT.as_dict()},
            )
        response = await self.client.send(request, idempotent=idempotent)
        if response.is_success or (redirect and response.has_redirect_location):
            return response
        raise response_error(request, response)


def _headers_missing_from_streams(url: str, stream: MultipartStream) -> httpx2.Headers:
    return httpx2.Headers(
        {
            "Host": httpx2.URL(url).netloc.decode("ascii"),
            "Content-Type": stream.content_type,
            "Content-Length": str(stream.content_length),
        }
    )
