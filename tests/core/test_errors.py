from datetime import UTC, datetime

import httpx2 as http
import pytest

from atlassify import (
    AtlassianError,
    AuthenticationFailed,
    Conflict,
    InsufficientScope,
    NotFound,
    PermissionDenied,
    RateLimited,
    ReauthorizationRequired,
    ServerError,
    ValidationFailed,
)
from atlassify.core.errors import response_error, retry_after

URL = "https://example.atlassian.net/rest/api/3/issue"


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (400, ValidationFailed),
        (401, AuthenticationFailed),
        (403, PermissionDenied),
        (404, NotFound),
        (409, Conflict),
        (429, RateLimited),
        (500, ServerError),
        (503, ServerError),
        (422, AtlassianError),
    ],
)
def test_error_mapping(status: int, kind: type[AtlassianError]) -> None:
    data = {"errors": {"summary": "Missing"}, "errorMessages": ["Not valid"]}
    err = response_error(http.Request("POST", URL), http.Response(status, json=data))
    assert type(err) is kind
    assert (err.status, err.method, err.url, err.body) == (status, "POST", URL, data)
    if isinstance(err, ValidationFailed):
        assert err.error_messages == ["Not valid"]
        assert err.field_errors == {"summary": "Missing"}


def test_retry_after_and_non_json() -> None:
    assert (
        retry_after(
            "Wed, 21 Oct 2015 07:28:00 GMT", datetime(2015, 10, 21, 7, 27, tzinfo=UTC)
        )
        == 60
    )
    assert retry_after("NaN") is None
    assert retry_after("bad") is None
    assert retry_after("-4") == 0
    assert (
        response_error(http.Request("GET", URL), http.Response(502, text="oops")).body
        == "oops"
    )


@pytest.mark.parametrize(
    "body", [None, "bad request", {"errorMessages": "bad", "errors": []}]
)
def test_unstructured_validation_error(body: object) -> None:
    error = ValidationFailed("invalid", body=body)
    assert error.error_messages == []
    assert error.field_errors == {}
    assert error.body == body


def test_missing_scope_is_a_permission_problem() -> None:
    body = {"code": 401, "message": "Unauthorized; scope does not match"}
    error = response_error(http.Request("GET", URL), http.Response(401, json=body))
    assert type(error) is InsufficientScope
    assert isinstance(error, PermissionDenied)
    assert error.message == "Unauthorized; scope does not match"


def test_revoked_grant_asks_for_new_consent() -> None:
    body = {
        "error": "invalid_grant",
        "error_description": "Unknown or invalid refresh token.",
    }
    request = http.Request("POST", "https://auth.atlassian.com/oauth/token")
    error = response_error(request, http.Response(403, json=body))
    assert type(error) is ReauthorizationRequired
    assert isinstance(error, AuthenticationFailed)
    assert error.message == "Unknown or invalid refresh token."
