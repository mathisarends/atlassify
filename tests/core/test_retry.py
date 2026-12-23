import httpx2 as http
import pytest

from atlassify import HttpxTransport, NetworkError, RetryPolicy

URL = "https://example.atlassian.net/rest/api/3/issue"
pytestmark = pytest.mark.anyio


def test_backoff_bounds() -> None:
    assert 0 <= RetryPolicy().delay(1) <= 0.5
    assert 0 <= RetryPolicy(max_delay_seconds=2).delay(30) <= 2
    with pytest.raises(ValueError, match="Attempts must be positive"):
        RetryPolicy(max_attempts=0)


retry_cases = pytest.mark.parametrize(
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


@retry_cases
async def test_network_failure(
    method: str, *, override: bool | None, attempts: int
) -> None:
    calls: list[http.Request] = []
    delays: list[float] = []

    async def sleep(value: float) -> None:
        delays.append(value)

    def handler(request: http.Request) -> http.Response:
        calls.append(request)
        raise http.ConnectError("unavailable")

    policy = RetryPolicy(max_attempts=3, sleep=sleep)
    async with http.AsyncClient(transport=http.MockTransport(handler)) as client:
        with pytest.raises(NetworkError) as ctx:
            await policy.send(
                HttpxTransport(client), http.Request(method, URL), idempotent=override
            )
    assert ctx.value.url == URL
    assert len(calls) == attempts
    assert len(delays) == attempts - 1


@retry_cases
async def test_server_error(
    method: str, *, override: bool | None, attempts: int
) -> None:
    calls: list[http.Request] = []
    delays: list[float] = []

    async def sleep(value: float) -> None:
        delays.append(value)

    def handler(request: http.Request) -> http.Response:
        calls.append(request)
        return http.Response(502)

    policy = RetryPolicy(max_attempts=3, sleep=sleep)
    async with http.AsyncClient(transport=http.MockTransport(handler)) as client:
        response = await policy.send(
            HttpxTransport(client), http.Request(method, URL), idempotent=override
        )
    assert response.status_code == 502
    assert len(calls) == attempts
    assert len(delays) == attempts - 1


@pytest.mark.parametrize(
    ("header", "attempts", "waited", "status"),
    [("2", 2, [2.0], 200), ("3600", 1, [], 429)],
)
async def test_retry_after_is_honored_up_to_the_limit(
    header: str, attempts: int, waited: list[float], status: int
) -> None:
    calls: list[http.Request] = []
    delays: list[float] = []

    async def sleep(value: float) -> None:
        delays.append(value)

    def handler(request: http.Request) -> http.Response:
        calls.append(request)
        return http.Response(
            429 if len(calls) == 1 else 200, headers={"Retry-After": header}
        )

    policy = RetryPolicy(max_retry_after_seconds=60, sleep=sleep)
    async with http.AsyncClient(transport=http.MockTransport(handler)) as client:
        response = await policy.send(HttpxTransport(client), http.Request("POST", URL))
    assert response.status_code == status
    assert len(calls) == attempts
    assert delays == waited
