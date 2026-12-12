from collections.abc import Iterable
from time import time
from typing import Protocol
from urllib.parse import quote, urlencode

import anyio
import httpx2
from pydantic import BaseModel, ConfigDict, Field

from .auth import Product
from .errors import AuthenticationFailed, response_error
from .models import ResponseModel
from .retry import RetryPolicy
from .transport import HttpxTransport, Transport


class Tokens(BaseModel):
    """Persist expires_at as UTC seconds since the Unix epoch."""

    model_config = ConfigDict(frozen=True)
    access_token: str = Field(repr=False, min_length=1)
    refresh_token: str = Field(repr=False, min_length=1)
    expires_at: float


class AccessibleResource(ResponseModel):
    id: str
    name: str
    url: str
    scopes: list[str]

    @property
    def cloud_id(self) -> str:
        return self.id


class TokenStore(Protocol):
    async def load(self, tenant_id: str) -> Tokens | None:
        """Return the latest token pair for this tenant, or None before authorization."""
        ...

    async def save(self, tenant_id: str, tokens: Tokens) -> None:
        """Atomically replace both tokens and their expiry for this tenant."""
        ...


class InMemoryTokenStore:
    def __init__(self) -> None:
        self._tokens: dict[str, Tokens] = {}
        self._locks: dict[str, anyio.Lock] = {}

    async def load(self, tenant_id: str) -> Tokens | None:
        return self._tokens.get(tenant_id)

    async def save(self, tenant_id: str, tokens: Tokens) -> None:
        self._tokens[tenant_id] = tokens

    def refresh_lock(self, tenant_id: str) -> anyio.Lock:
        return self._locks.setdefault(tenant_id, anyio.Lock())


def authorization_url(client_id: str, redirect_uri: str, scopes: Iterable[str], state: str) -> str:
    if not state:
        raise ValueError("Supply a random OAuth state bound to the current session")
    if isinstance(scopes, str):
        scopes = scopes.split()
    params = urlencode(
        {
            "audience": "api.atlassian.com",
            "client_id": client_id,
            "scope": " ".join(dict.fromkeys([*scopes, "offline_access"])),
            "redirect_uri": redirect_uri,
            "state": state,
            "response_type": "code",
            "prompt": "consent",
        }
    )
    return f"https://auth.atlassian.com/authorize?{params}"


async def _token(
    payload: dict[str, str], transport: Transport | None, retry: RetryPolicy
) -> Tokens:
    request = httpx2.Request("POST", "https://auth.atlassian.com/oauth/token", json=payload)
    data = (await _send(request, transport, retry)).json()
    if not data.get("refresh_token") or not data.get("access_token") or "expires_in" not in data:
        raise AuthenticationFailed(
            "Incomplete OAuth token response. Check offline_access consent.",
            method="POST",
            url=str(request.url),
        )
    return Tokens(
        access_token=data["access_token"],
        refresh_token=data["refresh_token"],
        expires_at=time() + float(data["expires_in"]),
    )


async def _send(
    request: httpx2.Request, transport: Transport | None, retry: RetryPolicy
) -> httpx2.Response:
    if transport is None:
        async with httpx2.AsyncClient(http2=True) as client:
            return await _send(request, HttpxTransport(client), retry)
    response = await retry.send(transport, request)
    if not response.is_success:
        raise response_error(request, response)
    return response


async def exchange_code(
    code: str,
    *,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    transport: Transport | None = None,
    retry: RetryPolicy = RetryPolicy(),
) -> Tokens:
    return await _token(
        {
            "grant_type": "authorization_code",
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
        },
        transport,
        retry,
    )


async def accessible_resources(
    access_token: str, *, transport: Transport | None = None, retry: RetryPolicy = RetryPolicy()
) -> list[AccessibleResource]:
    request = httpx2.Request(
        "GET",
        "https://api.atlassian.com/oauth/token/accessible-resources",
        headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
    )
    return [
        AccessibleResource.model_validate(item)
        for item in (await _send(request, transport, retry)).json()
    ]


class OAuth3LO:
    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        tenant_id: str,
        cloud_id: str,
        token_store: TokenStore,
        refresh_skew: float = 60,
        refresh_lock: anyio.Lock | None = None,
        retry: RetryPolicy = RetryPolicy(),
    ) -> None:
        if not cloud_id or cloud_id in {".", ".."}:
            raise ValueError("Select a cloud_id from accessible_resources")
        self.cloud_id = cloud_id
        self.tenant_id = tenant_id
        self._store = token_store
        self._client_id = client_id
        self._client_secret = client_secret
        self._refresh_skew = refresh_skew
        self._retry = retry
        if refresh_lock is None and isinstance(token_store, InMemoryTokenStore):
            refresh_lock = token_store.refresh_lock(tenant_id)
        self._lock = refresh_lock or anyio.Lock()

    def base_url(self, product: Product, site: str | None) -> str:
        return f"https://api.atlassian.com/ex/{product}/{quote(self.cloud_id, safe='')}"

    async def _current(
        self, request: httpx2.Request, transport: Transport, *, rejected: bool
    ) -> Tokens:
        async with self._lock:
            tokens = await self._store.load(self.tenant_id)
            if tokens is None:
                raise AuthenticationFailed(
                    "No OAuth tokens stored for this tenant",
                    method=request.method,
                    url=str(request.url),
                )
            # Another request may already have rotated the rejected pair.
            if rejected:
                if request.headers["Authorization"] != f"Bearer {tokens.access_token}":
                    return tokens
            elif time() + self._refresh_skew < tokens.expires_at:
                return tokens
            with anyio.CancelScope(shield=True):
                fresh = await _token(
                    {
                        "grant_type": "refresh_token",
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "refresh_token": tokens.refresh_token,
                    },
                    transport,
                    self._retry,
                )
                await self._store.save(self.tenant_id, fresh)
                return fresh
            raise AuthenticationFailed("OAuth rotation cancelled")

    async def sign(self, request: httpx2.Request, transport: Transport) -> None:
        tokens = await self._current(request, transport, rejected=False)
        request.headers["Authorization"] = f"Bearer {tokens.access_token}"

    async def on_unauthorized(self, request: httpx2.Request, transport: Transport) -> bool:
        tokens = await self._current(request, transport, rejected=True)
        request.headers["Authorization"] = f"Bearer {tokens.access_token}"
        return True
