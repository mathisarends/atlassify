from collections import OrderedDict
from collections.abc import Iterable
from types import TracebackType
from typing import Self

import httpx2

from . import adf, oauth
from .confluence import ConfluenceClient
from .core import (
    AtlassianError,
    AuthenticationFailed,
    AuthStrategy,
    BasicTokenAuth,
    Client,
    Conflict,
    HttpxTransport,
    InsufficientScope,
    InvalidArgument,
    NetworkError,
    NotFound,
    PermissionDenied,
    RateLimited,
    ReauthorizationRequired,
    RetryPolicy,
    ServerError,
    Transport,
    Upload,
    ValidationFailed,
    connect,
)
from .jira import JiraClient
from .oauth import InMemoryTokenStore, OAuth3LO, TenantLocks, Tokens, TokenStore

_MAX_SITES = 256


class Atlassian(Client):
    def __init__(
        self,
        *,
        auth: AuthStrategy,
        site: str | None = None,
        transport: Transport | None = None,
        http_client: httpx2.AsyncClient | None = None,
        retry: RetryPolicy = RetryPolicy(),
        metadata_ttl: float = 300,
        dedupe_ttl: float = 30,
    ) -> None:
        super().__init__(
            auth=auth,
            site=site,
            transport=transport,
            http_client=http_client,
            retry=retry,
        )
        self.jira = JiraClient(
            auth=auth,
            site=site,
            transport=self.transport,
            retry=retry,
            metadata_ttl=metadata_ttl,
            dedupe_ttl=dedupe_ttl,
        )
        self.confluence = ConfluenceClient(
            auth=auth, site=site, transport=self.transport, retry=retry
        )


class OAuthApp:
    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        token_store: TokenStore,
        transport: Transport | None = None,
        http_client: httpx2.AsyncClient | None = None,
        retry: RetryPolicy = RetryPolicy(),
    ) -> None:
        self._connection = connect(transport, http_client)
        self._transport = self._connection.transport
        self._client_id = client_id
        self._client_secret = client_secret
        self._store = token_store
        self._retry = retry
        self._sites: OrderedDict[str, Atlassian] = OrderedDict()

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

    def authorization_url(
        self, redirect_uri: str, scopes: Iterable[str], state: str
    ) -> str:
        return oauth.authorization_url(
            self._client_id, redirect_uri=redirect_uri, scopes=scopes, state=state
        )

    async def connect(
        self, tenant_id: str, code: str, *, redirect_uri: str
    ) -> list[oauth.AccessibleResource]:
        tokens = await oauth.exchange_code(
            code,
            client_id=self._client_id,
            client_secret=self._client_secret,
            redirect_uri=redirect_uri,
            transport=self._transport,
            retry=self._retry,
        )
        async with self._store.lock(tenant_id):
            await self._store.save(tenant_id, tokens)
        self.forget(tenant_id)
        return await oauth.accessible_sites(
            tokens.access_token, transport=self._transport, retry=self._retry
        )

    def site(
        self, tenant_id: str, cloud_id: str, *, url: str | None = None
    ) -> Atlassian:
        key = f"{tenant_id}\0{cloud_id}"
        client = self._sites.get(key)
        if client is None:
            auth = OAuth3LO(
                client_id=self._client_id,
                client_secret=self._client_secret,
                tenant_id=tenant_id,
                cloud_id=cloud_id,
                token_store=self._store,
                retry=self._retry,
            )
            client = Atlassian(
                auth=auth, site=url, transport=self._transport, retry=self._retry
            )
            self._sites[key] = client
            if len(self._sites) > _MAX_SITES:
                self._sites.popitem(last=False)
        self._sites.move_to_end(key)
        return client

    def forget(self, tenant_id: str) -> None:
        for key in [key for key in self._sites if key.startswith(f"{tenant_id}\0")]:
            del self._sites[key]


__all__ = [
    "Atlassian",
    "AtlassianError",
    "AuthStrategy",
    "AuthenticationFailed",
    "BasicTokenAuth",
    "Conflict",
    "ConfluenceClient",
    "HttpxTransport",
    "InMemoryTokenStore",
    "InsufficientScope",
    "InvalidArgument",
    "JiraClient",
    "NetworkError",
    "NotFound",
    "OAuth3LO",
    "OAuthApp",
    "PermissionDenied",
    "RateLimited",
    "ReauthorizationRequired",
    "RetryPolicy",
    "ServerError",
    "TenantLocks",
    "TokenStore",
    "Tokens",
    "Transport",
    "Upload",
    "ValidationFailed",
    "adf",
    "oauth",
]
