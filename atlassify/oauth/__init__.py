"""Authorize an application and discover the user's connected sites."""

from ..core.oauth import (  # smelt: ignore[VIS012] -- Keep the public atlassify.oauth API.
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
