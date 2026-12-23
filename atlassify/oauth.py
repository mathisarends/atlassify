from collections.abc import Iterable
from contextlib import AbstractAsyncContextManager
from time import time
from typing import Any, Protocol, override
from urllib.parse import urlencode
from weakref import WeakValueDictionary

import anyio
import httpx2
from pydantic import BaseModel, ConfigDict, Field

from .core import (
    AuthenticationFailed,
    AuthStrategy,
    HttpxTransport,
    InvalidArgument,
    Product,
    ReauthorizationRequired,
    ResponseModel,
    RetryPolicy,
    Transport,
    gateway_url,
    response_error,
)


class Tokens(BaseModel):
    model_config = ConfigDict(frozen=True)
    access_token: str = Field(repr=False, min_length=1)
    refresh_token: str = Field(repr=False, min_length=1)
    expires_at: float = Field(description="UTC seconds since the Unix epoch.")
    scopes: tuple[str, ...] = ()


class AccessibleResource(ResponseModel):
    id: str
    name: str
    url: str
    scopes: list[str]
    avatar_url: str | None = None

    @property
    def cloud_id(self) -> str:
        return self.id


class TokenStore(Protocol):
    async def load(self, tenant_id: str) -> Tokens | None:
        """Return the tenant's latest token pair, or None before authorization."""
        ...

    async def save(self, tenant_id: str, tokens: Tokens) -> None:
        """Atomically replace both tokens and their expiry for this tenant."""
        ...

    def lock(self, tenant_id: str) -> AbstractAsyncContextManager[None]:
        """Serialize the tenant's token rotation across clients sharing the store."""
        ...


# smelt: ignore-next[idioms/prefer-callable-instance] -- TokenStore prescribes lock.
class TenantLocks:
    def __init__(self) -> None:
        self._locks: WeakValueDictionary[str, anyio.Lock] = WeakValueDictionary()

    def lock(self, tenant_id: str) -> anyio.Lock:
        return self._locks.setdefault(tenant_id, anyio.Lock())


class InMemoryTokenStore(TenantLocks):
    def __init__(self) -> None:
        super().__init__()
        self._tokens: dict[str, Tokens] = {}

    async def load(self, tenant_id: str) -> Tokens | None:
        return self._tokens.get(tenant_id)

    async def save(self, tenant_id: str, tokens: Tokens) -> None:
        self._tokens[tenant_id] = tokens


def authorization_url(
    client_id: str, *, redirect_uri: str, scopes: Iterable[str], state: str
) -> str:
    if not state:
        raise InvalidArgument(
            "Supply a random OAuth state bound to the current session"
        )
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
    request = httpx2.Request(
        "POST", "https://auth.atlassian.com/oauth/token", json=payload
    )
    rotation_can_be_replayed = payload["grant_type"] == "refresh_token"
    response = await _send(
        request, transport, retry, idempotent=rotation_can_be_replayed
    )
    data = response.json()
    if (
        not data.get("refresh_token")
        or not data.get("access_token")
        or "expires_in" not in data
    ):
        raise AuthenticationFailed(
            "Incomplete OAuth token response. Check offline_access consent.",
            method="POST",
            url=str(request.url),
        )
    return Tokens(
        access_token=data["access_token"],
        refresh_token=data["refresh_token"],
        expires_at=time() + float(data["expires_in"]),
        scopes=tuple(str(data.get("scope") or "").split()),
    )


async def _send(
    request: httpx2.Request,
    transport: Transport | None,
    retry: RetryPolicy,
    *,
    idempotent: bool | None = None,
) -> httpx2.Response:
    if transport is None:
        owned = HttpxTransport()
        try:
            return await _send(request, owned, retry, idempotent=idempotent)
        finally:
            await owned.aclose()
    response = await retry.send(transport, request, idempotent=idempotent)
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


async def accessible_sites(
    access_token: str,
    *,
    transport: Transport | None = None,
    retry: RetryPolicy = RetryPolicy(),
) -> list[AccessibleResource]:
    merged: dict[str, dict[str, Any]] = {}
    for resource in await accessible_resources(
        access_token, transport=transport, retry=retry
    ):
        entry = merged.setdefault(resource.id, {**resource.raw, "scopes": []})
        entry["scopes"] = list(dict.fromkeys([*entry["scopes"], *resource.scopes]))
    return [AccessibleResource.model_validate(entry) for entry in merged.values()]


async def accessible_resources(
    access_token: str,
    *,
    transport: Transport | None = None,
    retry: RetryPolicy = RetryPolicy(),
) -> list[AccessibleResource]:
    request = httpx2.Request(
        "GET",
        "https://api.atlassian.com/oauth/token/accessible-resources",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        },
    )
    return [
        AccessibleResource.model_validate(item)
        for item in (await _send(request, transport, retry)).json()
    ]


class OAuth3LO(AuthStrategy):
    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        tenant_id: str,
        cloud_id: str,
        token_store: TokenStore,
        refresh_skew: float = 60,
        retry: RetryPolicy = RetryPolicy(),
    ) -> None:
        gateway_url("jira", cloud_id)
        self.cloud_id = cloud_id
        self.tenant_id = tenant_id
        self._store = token_store
        self._client_id = client_id
        self._client_secret = client_secret
        self._refresh_skew = refresh_skew
        self._retry = retry
        self._cached: Tokens | None = None

    @override
    def base_url(self, product: Product, site: str | None) -> str:
        return gateway_url(product, self.cloud_id)

    async def _current(
        self,
        request: httpx2.Request,
        transport: Transport,
        *,
        rejected: str | None = None,
    ) -> Tokens:
        async with self._store.lock(self.tenant_id):
            tokens = await self._store.load(self.tenant_id)
            if tokens is None:
                raise ReauthorizationRequired(
                    "No OAuth tokens stored for this tenant",
                    method=request.method,
                    url=str(request.url),
                )
            if rejected is None:
                usable = self._fresh(tokens)
            else:
                rotated_elsewhere = rejected != f"Bearer {tokens.access_token}"
                usable = rotated_elsewhere
            if not usable:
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
                    tokens = fresh.model_copy(
                        update={"scopes": fresh.scopes or tokens.scopes}
                    )
                    await self._store.save(self.tenant_id, tokens)
            self._cached = tokens
            return tokens

    def _fresh(self, tokens: Tokens) -> bool:
        return time() + self._refresh_skew < tokens.expires_at

    @override
    async def sign(self, request: httpx2.Request, transport: Transport) -> None:
        tokens = self._cached
        if tokens is None or not self._fresh(tokens):
            tokens = await self._current(request, transport)
        request.headers["Authorization"] = f"Bearer {tokens.access_token}"

    @override
    async def on_unauthorized(
        self, request: httpx2.Request, transport: Transport
    ) -> bool:
        tokens = await self._current(
            request, transport, rejected=request.headers["Authorization"]
        )
        request.headers["Authorization"] = f"Bearer {tokens.access_token}"
        return True
