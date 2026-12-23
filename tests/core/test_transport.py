import httpx2 as http
import pytest

from atlassify import (
    BasicTokenAuth,
    HttpxTransport,
    JiraClient,
    RateLimited,
    RetryPolicy,
)

pytestmark = pytest.mark.anyio


async def test_rate_limit_and_hooks() -> None:
    requests: list[str] = []
    responses: list[int] = []
    delays: list[float] = []

    async def on_request(request: http.Request) -> None:
        requests.append(request.method)

    async def on_response(response: http.Response) -> None:
        responses.append(response.status_code)

    async def sleep(delay: float) -> None:
        delays.append(delay)

    def handler(request: http.Request) -> http.Response:
        return http.Response(429, headers={"Retry-After": "42"})

    async with http.AsyncClient(transport=http.MockTransport(handler)) as client:
        transport = HttpxTransport(
            client, on_request=on_request, on_response=on_response
        )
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
    assert delays == [42]
    assert requests == ["POST", "POST"]
    assert responses == [429, 429]
