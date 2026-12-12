"""Async clients for Jira and Confluence Cloud."""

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
    InMemoryTokenStore,
    NetworkError,
    NotFound,
    OAuth3LO,
    PermissionDenied,
    RateLimited,
    RetryPolicy,
    ServerError,
    Tokens,
    TokenStore,
    Transport,
    ValidationFailed,
)
from .jira import JiraClient


class Atlassian(Client):
    """Jira and Confluence clients sharing one transport and auth strategy."""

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
            auth=auth, site=site, transport=transport, http_client=http_client, retry=retry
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
    "JiraClient",
    "NetworkError",
    "NotFound",
    "OAuth3LO",
    "PermissionDenied",
    "RateLimited",
    "RetryPolicy",
    "ServerError",
    "TokenStore",
    "Tokens",
    "Transport",
    "ValidationFailed",
    "adf",
    "oauth",
]
