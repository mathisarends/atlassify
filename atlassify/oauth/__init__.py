"""Authorize an application and discover the user's connected sites."""

# smelt: ignore-next[api/foreign-reexport] -- Keep the public atlassify.oauth API.
from ..core.oauth import (
    AccessibleResource,
    InMemoryTokenStore,
    OAuth3LO,
    TenantLocks,
    Tokens,
    TokenStore,
    accessible_resources,
    accessible_sites,
    authorization_url,
    exchange_code,
)

__all__ = [
    "AccessibleResource",
    "InMemoryTokenStore",
    "OAuth3LO",
    "TenantLocks",
    "TokenStore",
    "Tokens",
    "accessible_resources",
    "accessible_sites",
    "authorization_url",
    "exchange_code",
]
