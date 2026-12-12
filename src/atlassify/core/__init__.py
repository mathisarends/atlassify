"""Shared ports and infrastructure."""

from .auth import AuthStrategy, BasicTokenAuth
from .client import API, Client, Files, segment
from .errors import (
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
from .models import RequestModel, ResponseModel, is_json_array, is_json_object
from .oauth import InMemoryTokenStore, OAuth3LO, Tokens, TokenStore
from .pagination import CursorPaginator, OffsetPaginator, Page, TokenPaginator
from .retry import RetryPolicy
from .transport import HttpxTransport, Transport

__all__ = [
    "API",
    "AtlassianError",
    "AuthStrategy",
    "AuthenticationFailed",
    "BasicTokenAuth",
    "Client",
    "Conflict",
    "CursorPaginator",
    "Files",
    "HttpxTransport",
    "InMemoryTokenStore",
    "NetworkError",
    "NotFound",
    "OAuth3LO",
    "OffsetPaginator",
    "Page",
    "PermissionDenied",
    "RateLimited",
    "RequestModel",
    "ResponseModel",
    "RetryPolicy",
    "ServerError",
    "TokenPaginator",
    "TokenStore",
    "Tokens",
    "Transport",
    "ValidationFailed",
    "is_json_array",
    "is_json_object",
    "segment",
]
