"""Authorize an application and discover the user's connected sites."""

from ..core.oauth import (  # smelt: ignore[VIS012] -- Keep the public atlassify.oauth API.
    AccessibleResource,
    InMemoryTokenStore,
    OAuth3LO,
    Tokens,
    TokenStore,
    accessible_resources,
    authorization_url,
    exchange_code,
)

__all__ = [
    "AccessibleResource",
    "InMemoryTokenStore",
    "OAuth3LO",
    "TokenStore",
    "Tokens",
    "accessible_resources",
    "authorization_url",
    "exchange_code",
]
