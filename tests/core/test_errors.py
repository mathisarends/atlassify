from datetime import UTC, datetime

import httpx2 as http
import pytest

from atlassify import (
    AtlassianError,
    AuthenticationFailed,
    Conflict,
    NotFound,
    PermissionDenied,
    RateLimited,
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
        retry_after("Wed, 21 Oct 2015 07:28:00 GMT", datetime(2015, 10, 21, 7, 27, tzinfo=UTC))
        == 60
    )
    assert retry_after("NaN") is None
    assert retry_after("bad") is None
    assert retry_after("-4") == 0
    assert response_error(http.Request("GET", URL), http.Response(502, text="oops")).body == "oops"


@pytest.mark.parametrize("body", [None, "bad request", {"errorMessages": "bad", "errors": []}])
def test_unstructured_validation_error(body: object) -> None:
    error = ValidationFailed("invalid", body=body)
    assert error.error_messages == []
    assert error.field_errors == {}
    assert error.body == body
