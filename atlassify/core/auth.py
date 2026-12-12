import re
from base64 import b64encode
from typing import Literal, Protocol
from urllib.parse import quote, urlsplit

import httpx2

from .transport import Transport

type Product = Literal["jira", "confluence"]


def gateway_url(product: Product, cloud_id: str) -> str:
    """Address a site through api.atlassian.com, as OAuth and scoped API tokens require."""
    if not cloud_id or cloud_id in {".", ".."}:
        raise ValueError("Select a cloud_id from accessible_resources")
    return f"https://api.atlassian.com/ex/{product}/{quote(cloud_id, safe='')}"


def site_origin(site: str | None) -> str | None:
    """Return the browser origin for a site slug, host or URL, used to build web links."""
    value = (site or "").strip().rstrip("/")
    if not value:
        return None
    if "://" not in value:
        value = "https://" + (value if "." in value else f"{value}.atlassian.net")
    parts = urlsplit(value)
    if parts.scheme != "https" or parts.hostname is None:
        return None
    return f"https://{parts.hostname}"


class AuthStrategy(Protocol):
    def base_url(self, product: Product, site: str | None) -> str:
        """Return the product's API origin and optional prefix without a trailing slash."""
        ...

    async def sign(self, request: httpx2.Request, transport: Transport) -> None:
        """Set credentials on the outgoing request, refreshing them if necessary."""
        ...

    async def on_unauthorized(self, request: httpx2.Request, transport: Transport) -> bool:
        """Return true after re-signing a rejected request for a single replay."""
        ...


class BasicTokenAuth:
    """Pass cloud_id for an API token with scopes, which only works through the gateway."""

    def __init__(self, email: str, api_token: str, *, cloud_id: str | None = None) -> None:
        self._authorization = "Basic " + b64encode(f"{email}:{api_token}".encode()).decode()
        self._cloud_id = cloud_id

    def base_url(self, product: Product, site: str | None) -> str:
        if self._cloud_id is not None:
            return gateway_url(product, self._cloud_id)
        slug = (site or "").removeprefix("https://").rstrip("/").removesuffix(".atlassian.net")
        if not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", slug):
            raise ValueError("BasicTokenAuth needs an Atlassian site name, e.g. site='example'")
        return f"https://{slug}.atlassian.net"

    async def sign(self, request: httpx2.Request, transport: Transport) -> None:
        request.headers["Authorization"] = self._authorization

    async def on_unauthorized(self, request: httpx2.Request, transport: Transport) -> bool:
        return False
