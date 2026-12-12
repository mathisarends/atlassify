from datetime import UTC, datetime

import httpx2 as http
import pytest

from atlassify import (
    Atlassian,
    AtlassianError,
    AuthenticationFailed,
    BasicTokenAuth,
    Conflict,
    HttpxTransport,
    JiraClient,
    NetworkError,
    NotFound,
    PermissionDenied,
    RateLimited,
    RetryPolicy,
    ServerError,
    ValidationFailed,
)
from atlassify.core.client import segment
from atlassify.core.errors import response_error, retry_after
from atlassify.core.pagination import CursorPaginator, OffsetPaginator, TokenPaginator

URL = "https://example.atlassian.net/rest/api/3/issue"
pytestmark = pytest.mark.anyio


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
def test_error_mapping(status, kind):
    data = {"errors": {"summary": "Missing"}, "errorMessages": ["Not valid"]}
    err = response_error(http.Request("POST", URL), http.Response(status, json=data))
    assert type(err) is kind
    assert (err.status, err.method, err.url, err.body) == (status, "POST", URL, data)
    if isinstance(err, ValidationFailed):
        assert err.error_messages == ["Not valid"]
        assert err.field_errors == {"summary": "Missing"}


def test_retry_delay_and_non_json():
    assert (
        retry_after("Wed, 21 Oct 2015 07:28:00 GMT", datetime(2015, 10, 21, 7, 27, tzinfo=UTC))
        == 60
    )
    assert retry_after("NaN") is None
    assert retry_after("bad") is None
    assert retry_after("-4") == 0
    assert response_error(http.Request("GET", URL), http.Response(502, text="oops")).body == "oops"
    assert 0 <= RetryPolicy().delay(1) <= 0.5
    assert 0 <= RetryPolicy(max_delay=2).delay(30) <= 2
    with pytest.raises(ValueError):
        RetryPolicy(max_attempts=0)


@pytest.mark.parametrize(
    ("method", "override", "attempts"),
    [
        ("GET", None, 3),
        ("DELETE", None, 3),
        ("PUT", None, 3),
        ("POST", None, 1),
        ("GET", False, 1),
        ("POST", True, 3),
    ],
)
@pytest.mark.parametrize("network", [True, False])
async def test_retry_rules(method, override, attempts, network):
    calls, delays = [], []

    async def sleep(value):
        delays.append(value)

    def handler(request):
        calls.append(request)
        if network:
            raise http.ConnectError("unavailable")
        return http.Response(502)

    policy = RetryPolicy(max_attempts=3, sleep=sleep)
    async with http.AsyncClient(transport=http.MockTransport(handler)) as client:
        op = policy.send(HttpxTransport(client), http.Request(method, URL), idempotent=override)
        if network:
            with pytest.raises(NetworkError) as ctx:
                await op
            assert ctx.value.url == URL
        else:
            assert (await op).status_code == 502
    assert len(calls) == attempts and len(delays) == attempts - 1


async def test_rate_limit_and_hooks():
    requests, responses, delays = [], [], []

    async def on_request(request):
        requests.append(request.method)

    async def on_response(response):
        responses.append(response.status_code)

    async def sleep(delay):
        delays.append(delay)

    def handler(request):
        return http.Response(429, headers={"Retry-After": "42"})

    async with http.AsyncClient(transport=http.MockTransport(handler)) as client:
        transport = HttpxTransport(client, on_request=on_request, on_response=on_response)
        async with JiraClient(
            site="example",
            auth=BasicTokenAuth("a", "b"),
            transport=transport,
            retry=RetryPolicy(max_attempts=2, sleep=sleep),
        ) as jira:
            with pytest.raises(RateLimited) as ctx:
                await jira.issues.add_remote_link("A-1", "https://test", "Run")
            assert ctx.value.retry_after == 42
        assert not client.is_closed
    assert delays == [42] and requests == ["POST", "POST"] and responses == [429, 429]


async def test_lifetime():
    auth = BasicTokenAuth("a", "b")
    async with Atlassian(site="https://example.atlassian.net/", auth=auth) as atl:
        transport = atl.transport
        assert isinstance(transport, HttpxTransport)
        assert atl.jira.transport is atl.confluence.transport is transport
        assert not transport.client.is_closed
        with pytest.raises(ValueError):
            JiraClient(auth=auth, transport=transport, http_client=transport.client)
    assert transport.client.is_closed
    with pytest.raises(ValueError):
        auth.base_url("jira", "invalid.example.com")
    with pytest.raises(ValueError):
        segment("..")
    assert segment("a/b") == "a%2Fb"


async def test_paginators():
    starts = []

    async def offset(start):
        starts.append(start)
        return {"values": [{"v": str(start)}], "startAt": start, "isLast": start == 1}

    def parse(data):
        return data["v"]

    assert [x async for x in OffsetPaginator(offset, parse, "fields")] == ["0", "1"]
    assert starts == [0, 1]

    async def token(value):
        return {"issues": [{"v": "item"}], "nextPageToken": "same"}

    with pytest.raises(AtlassianError, match="repeated"):
        _ = [x async for x in TokenPaginator(token, parse)]

    async def cursor(query):
        if query is None:
            return {"results": [], "_links": {"next": "https://other.invalid/path?cursor=abc"}}
        assert query == "cursor=abc"
        return {"results": [{"v": "last"}]}

    assert [x async for x in CursorPaginator(cursor, parse)] == ["last"]
