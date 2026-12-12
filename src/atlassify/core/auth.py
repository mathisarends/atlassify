import re
from base64 import b64encode
from typing import Literal, Protocol

import httpx2

from .transport import Transport

type Product = Literal["jira", "confluence"]


class AuthStrategy(Protocol):
    def base_url(self, product: Product, site: str | None) -> str: ...
    async def sign(self, request: httpx2.Request, transport: Transport) -> None: ...
    async def on_unauthorized(self, request: httpx2.Request, transport: Transport) -> bool: ...


class BasicTokenAuth:
    def __init__(self, email: str, api_token: str) -> None:
        self._authorization = "Basic " + b64encode(f"{email}:{api_token}".encode()).decode()

    def base_url(self, product: Product, site: str | None) -> str:
        slug = (site or "").removeprefix("https://").rstrip("/").removesuffix(".atlassian.net")
        if not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", slug):
            raise ValueError("BasicTokenAuth needs an Atlassian site name, e.g. site='example'")
        return f"https://{slug}.atlassian.net"

    async def sign(self, request: httpx2.Request, transport: Transport) -> None:
        request.headers["Authorization"] = self._authorization

    async def on_unauthorized(self, request: httpx2.Request, transport: Transport) -> bool:
        return False
