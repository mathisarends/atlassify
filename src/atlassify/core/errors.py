from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import isfinite

import httpx2

from .models import is_json_array, is_json_object


class AtlassianError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        method: str = "",
        url: str = "",
        body: object = None,
    ) -> None:
        self.message = message
        self.status = status
        self.method = method
        self.url = url
        self.body = body
        super().__init__(f"{method} {url} ({status}): {message}" if method else message)


class ValidationFailed(AtlassianError):
    def __init__(
        self,
        message: str,
        *,
        status: int | None = 400,
        method: str = "",
        url: str = "",
        body: object = None,
    ) -> None:
        super().__init__(message, status=status, method=method, url=url, body=body)
        self.error_messages = _messages(body)
        self.field_errors = _field_errors(body)


def _messages(body: object) -> list[str]:
    messages = body.get("errorMessages") if is_json_object(body) else None
    return [str(m) for m in messages] if is_json_array(messages) else []


def _field_errors(body: object) -> dict[str, str]:
    errors = body.get("errors") if is_json_object(body) else None
    return {str(k): str(v) for k, v in errors.items()} if is_json_object(errors) else {}


class AuthenticationFailed(AtlassianError):
    pass


class ReauthorizationRequired(AuthenticationFailed):
    """The grant is missing, expired or revoked. Restart the consent flow for this tenant."""


class PermissionDenied(AtlassianError):
    pass


class InsufficientScope(PermissionDenied):
    """The credential lacks a scope for this operation. Refreshing the token cannot help."""


class NotFound(AtlassianError):
    pass


class Conflict(AtlassianError):
    pass


class RateLimited(AtlassianError):
    retry_after: float | None = None


class ServerError(AtlassianError):
    pass


class NetworkError(AtlassianError):
    pass


def scope_mismatch(response: httpx2.Response) -> bool:
    """Atlassian's gateway answers a missing scope with 401 instead of 403."""
    return response.status_code == 401 and "scope does not match" in response.text


def _kind(response: httpx2.Response, body: object) -> type[AtlassianError]:
    status = response.status_code
    if scope_mismatch(response):
        return InsufficientScope
    if is_json_object(body) and body.get("error") == "invalid_grant":
        return ReauthorizationRequired
    return {
        400: ValidationFailed,
        401: AuthenticationFailed,
        403: PermissionDenied,
        404: NotFound,
        409: Conflict,
        429: RateLimited,
    }.get(status, ServerError if 500 <= status < 600 else AtlassianError)


def response_error(request: httpx2.Request, response: httpx2.Response) -> AtlassianError:
    status = response.status_code
    try:
        body: object = response.json()
    except ValueError:
        body = response.text
    kind = _kind(response, body)
    message = response.reason_phrase
    if is_json_object(body):
        message = str(
            body.get("message")
            or body.get("error_description")
            or body.get("errorMessages")
            or body.get("errors")
            or message
        )
    error = kind(message, status=status, method=request.method, url=str(request.url), body=body)
    if isinstance(error, RateLimited):
        error.retry_after = retry_after(response.headers.get("Retry-After"))
    return error


def retry_after(value: str | None, now: datetime | None = None) -> float | None:
    if value is None:
        return None
    try:
        seconds = float(value)
        return max(0.0, seconds) if isfinite(seconds) else None
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                date = date.replace(tzinfo=UTC)
            current = now if now is not None else datetime.now(UTC)
            return max(0.0, (date - current).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return None
