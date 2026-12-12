from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import isfinite

import httpx2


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
            return max(0.0, (date - (now or datetime.now(UTC))).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return None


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
        data = body if isinstance(body, dict) else {}
        messages = data.get("errorMessages", [])
        errors = data.get("errors", {})
        self.error_messages: list[str] = (
            [str(m) for m in messages] if isinstance(messages, list) else []
        )
        self.field_errors: dict[str, str] = (
            {str(k): str(v) for k, v in errors.items()} if isinstance(errors, dict) else {}
        )


class AuthenticationFailed(AtlassianError):
    pass


class PermissionDenied(AtlassianError):
    pass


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


def response_error(request: httpx2.Request, response: httpx2.Response) -> AtlassianError:
    status = response.status_code
    try:
        body = response.json()
    except ValueError:
        body = response.text
    kind: type[AtlassianError] = {
        400: ValidationFailed,
        401: AuthenticationFailed,
        403: PermissionDenied,
        404: NotFound,
        409: Conflict,
        429: RateLimited,
    }.get(status, ServerError if 500 <= status < 600 else AtlassianError)
    message = response.reason_phrase
    if isinstance(body, dict):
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
