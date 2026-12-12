"""Shared ports and infrastructure."""

from .auth import AuthStrategy, BasicTokenAuth
from .client import API, Client, Files, segment
from .errors import (
    AtlassianError,
    AuthenticationFailed,
    Conflict,
    InsufficientScope,
    NetworkError,
    NotFound,
    PermissionDenied,
    RateLimited,
    ReauthorizationRequired,
    ServerError,
    ValidationFailed,
)
from .models import RequestModel, ResponseModel, is_json_array, is_json_object
from .multipart import Upload
from .oauth import InMemoryTokenStore, OAuth3LO, TenantLocks, Tokens, TokenStore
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
    "InsufficientScope",
    "NetworkError",
    "NotFound",
    "OAuth3LO",
    "OffsetPaginator",
    "Page",
    "PermissionDenied",
    "RateLimited",
    "ReauthorizationRequired",
    "RequestModel",
    "ResponseModel",
    "RetryPolicy",
    "ServerError",
    "TenantLocks",
    "TokenPaginator",
    "TokenStore",
    "Tokens",
    "Transport",
    "Upload",
    "ValidationFailed",
    "is_json_array",
    "is_json_object",
    "segment",
]
