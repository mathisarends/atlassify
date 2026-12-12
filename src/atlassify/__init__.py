"""Async clients for Jira and Confluence Cloud."""

import httpx2

from . import adf, oauth
from .confluence import ConfluenceClient
from .core.auth import AuthStrategy, BasicTokenAuth
from .core.client import Client
from .core.errors import (
    AtlassianError,
    AuthenticationFailed,
    Conflict,
    NetworkError,
    NotFound,
    PermissionDenied,
    RateLimited,
    ServerError,
    ValidationFailed,
)
from .core.oauth import InMemoryTokenStore, OAuth3LO, Tokens, TokenStore
from .core.retry import RetryPolicy
from .core.transport import HttpxTransport, Transport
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
