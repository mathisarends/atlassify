import json
from typing import override
from urllib.parse import parse_qs, urlsplit

import anyio
import anyio.lowlevel
import httpx2 as http
import pytest

from atlassify import (
    Atlassian,
    AuthenticationFailed,
    HttpxTransport,
    InMemoryTokenStore,
    InsufficientScope,
    OAuth3LO,
    OAuthApp,
    ReauthorizationRequired,
    RetryPolicy,
    Tokens,
    ValidationFailed,
    oauth,
)
from tests.conftest import fixture

pytestmark = pytest.mark.anyio
CALLBACK = "https://example.test/consent?source=docs"
PAIR = {
    "access_token": "access-new",
    "refresh_token": "refresh-new",
    "expires_in": 3600,
}
NOW = 1_700_000_000


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(oauth, "time", lambda: NOW)


def strategy(store: InMemoryTokenStore) -> OAuth3LO:
    return OAuth3LO(
        client_id="app",
        client_secret="secret",
        tenant_id="tenant",
        cloud_id="abc",
        token_store=store,
        retry=RetryPolicy(base_delay_seconds=0),
    )


class CountingStore(InMemoryTokenStore):
    def __init__(self, tokens: Tokens) -> None:
        super().__init__()
        self.loads = 0
        self.seed = tokens

    @override
    async def load(self, tenant_id: str) -> Tokens | None:
        self.loads += 1
        return await super().load(tenant_id) or self.seed


def pair(expires_in: int = 999) -> Tokens:
    return Tokens(
        access_token="old", refresh_token="rotate", expires_at=NOW + expires_in
    )


def test_space_delimited_scopes() -> None:
    url = oauth.authorization_url(
        "app",
        redirect_uri=CALLBACK,
        scopes="read:jira-work write:jira-work",
        state="state",
    )
    assert parse_qs(urlsplit(url).query)["scope"] == [
        "read:jira-work write:jira-work offline_access"
    ]


async def test_consent_resources_and_code() -> None:
    link = urlsplit(
        oauth.authorization_url(
            "app",
            redirect_uri=CALLBACK,
            scopes=["read:jira-work", "offline_access"],
            state="state & value",
        )
    )
    assert link.netloc == "auth.atlassian.com"
    assert link.path == "/authorize"
    assert parse_qs(link.query) == {
        "client_id": ["app"],
        "redirect_uri": [CALLBACK],
        "scope": ["read:jira-work offline_access"],
        "audience": ["api.atlassian.com"],
        "response_type": ["code"],
        "state": ["state & value"],
        "prompt": ["consent"],
    }

    def handler(request: http.Request) -> http.Response:
        if request.method == "POST":
            assert str(request.url) == "https://auth.atlassian.com/oauth/token"
            assert json.loads(request.content) == {
                "client_id": "app",
                "client_secret": "secret",
                "code": "123",
                "redirect_uri": CALLBACK,
                "grant_type": "authorization_code",
            }
            return http.Response(200, json=PAIR)
        assert (
            str(request.url)
            == "https://api.atlassian.com/oauth/token/accessible-resources"
        )
        assert request.headers["Authorization"] == "Bearer access-new"
        return http.Response(
            200,
            json=[
                {
                    "id": key,
                    "name": key,
                    "scopes": ["read:jira-work"],
                    "url": f"https://{key}.atlassian.net",
                }
                for key in ["a", "b"]
            ],
        )

    async with http.AsyncClient(transport=http.MockTransport(handler)) as client:
        transport = HttpxTransport(client)
        tokens = await oauth.exchange_code(
            "123",
            client_id="app",
            client_secret="secret",
            redirect_uri=CALLBACK,
            transport=transport,
        )
        assert tokens.expires_at == NOW + 3600
        assert tokens.refresh_token == "refresh-new"
        assert "refresh-new" not in repr(tokens)
        resources = await oauth.accessible_resources(
            tokens.access_token, transport=transport
        )
        assert [r.cloud_id for r in resources] == ["a", "b"]


@pytest.mark.parametrize("expired", [True, False])
async def test_parallel_rotation(*, expired: bool) -> None:
    store = InMemoryTokenStore()
    await store.save(
        "tenant",
        Tokens(
            access_token="old",
            refresh_token="rotate",
            expires_at=NOW + (5 if expired else 999),
        ),
    )
    refreshes: list[dict[str, str]] = []
    rejected: list[http.URL] = []

    async def handler(request: http.Request) -> http.Response:
        if request.url.host == "auth.atlassian.com":
            refreshes.append(json.loads(request.content))
            await anyio.lowlevel.checkpoint()
            return http.Response(200, json=PAIR)
        assert request.url.host == "api.atlassian.com"
        if request.headers["Authorization"] == "Bearer old":
            rejected.append(request.url)
            await anyio.lowlevel.checkpoint()
            return http.Response(401)
        assert request.headers["Authorization"] == "Bearer access-new"
        saved = await store.load("tenant")
        assert saved is not None
        assert saved.refresh_token == "refresh-new"
        if request.url.path == "/ex/jira/abc/rest/api/3/issue/SHOP-12":
            return http.Response(200, json=fixture("jira/issue"))
        assert request.url.path == "/ex/confluence/abc/wiki/api/v2/pages/12"
        return http.Response(200, json=fixture("confluence/page"))

    async with (
        http.AsyncClient(transport=http.MockTransport(handler)) as client,
        Atlassian(auth=strategy(store), http_client=client) as first,
        Atlassian(auth=strategy(store), http_client=client) as second,
        anyio.create_task_group() as group,
    ):
        for _ in range(5):
            group.start_soon(first.jira.issues.get, "SHOP-12")
            group.start_soon(second.confluence.pages.get, "12")
    assert bool(rejected) != expired
    assert refreshes == [
        {
            "grant_type": "refresh_token",
            "refresh_token": "rotate",
            "client_id": "app",
            "client_secret": "secret",
        }
    ]


async def test_refusal_after_refresh_and_missing_tokens() -> None:
    requests: list[str] = []

    def handler(request: http.Request) -> http.Response:
        requests.append(request.url.host)
        if request.url.host == "auth.atlassian.com":
            return http.Response(200, json=PAIR)
        return http.Response(401)

    store = InMemoryTokenStore()
    async with (
        http.AsyncClient(transport=http.MockTransport(handler)) as client,
        Atlassian(auth=strategy(store), http_client=client) as atl,
    ):
        with pytest.raises(AuthenticationFailed, match="No OAuth tokens"):
            await atl.jira.issues.get("A-1")
        await store.save(
            "tenant", Tokens(access_token="a", refresh_token="r", expires_at=NOW + 999)
        )
        with pytest.raises(AuthenticationFailed) as ctx:
            await atl.jira.issues.get("A-1")
        assert ctx.value.status == 401
        assert requests == [
            "api.atlassian.com",
            "auth.atlassian.com",
            "api.atlassian.com",
        ]


@pytest.mark.parametrize(
    ("status", "error"), [(200, AuthenticationFailed), (400, ValidationFailed)]
)
async def test_exchange_errors(status: int, error: type[Exception]) -> None:
    with pytest.raises(ValueError, match="random OAuth state"):
        oauth.authorization_url("id", redirect_uri="uri", scopes=[], state="")
    async with http.AsyncClient(
        transport=http.MockTransport(lambda r: http.Response(status, json={}))
    ) as client:
        with pytest.raises(error):
            await oauth.exchange_code(
                "x",
                client_id="a",
                client_secret="b",
                redirect_uri="uri",
                transport=HttpxTransport(client),
            )


async def test_valid_tokens_are_read_from_the_store_once() -> None:
    store = CountingStore(pair())
    issue = http.Response(200, json=fixture("jira/issue"))
    async with (
        http.AsyncClient(transport=http.MockTransport(lambda request: issue)) as client,
        Atlassian(auth=strategy(store), http_client=client) as atl,
    ):
        for _ in range(3):
            await atl.jira.issues.get("SHOP-12")
    assert store.loads == 1


async def test_missing_scope_does_not_rotate_the_grant() -> None:
    hosts: list[str] = []

    def handler(request: http.Request) -> http.Response:
        hosts.append(request.url.host)
        return http.Response(
            401, json={"code": 401, "message": "Unauthorized; scope does not match"}
        )

    async with (
        http.AsyncClient(transport=http.MockTransport(handler)) as client,
        Atlassian(auth=strategy(CountingStore(pair())), http_client=client) as atl,
    ):
        with pytest.raises(InsufficientScope, match="scope does not match"):
            await atl.jira.issues.get("SHOP-12")
    assert hosts == ["api.atlassian.com"]


async def test_revoked_grant_requires_reauthorization() -> None:
    def handler(request: http.Request) -> http.Response:
        assert request.url.host == "auth.atlassian.com"
        return http.Response(
            403,
            json={
                "error": "invalid_grant",
                "error_description": "Unknown or invalid refresh token.",
            },
        )

    async with (
        http.AsyncClient(transport=http.MockTransport(handler)) as client,
        Atlassian(
            auth=strategy(CountingStore(pair(expires_in=5))), http_client=client
        ) as atl,
    ):
        with pytest.raises(ReauthorizationRequired, match="invalid refresh token"):
            await atl.jira.issues.get("SHOP-12")


async def test_refresh_is_replayed_after_a_dropped_connection() -> None:
    store = CountingStore(pair(expires_in=5))
    refreshes: list[str] = []

    def handler(request: http.Request) -> http.Response:
        if request.url.host == "api.atlassian.com":
            return http.Response(200, json=fixture("jira/issue"))
        refreshes.append(json.loads(request.content)["refresh_token"])
        if len(refreshes) == 1:
            raise http.ReadError("dropped")
        return http.Response(200, json={**PAIR, "scope": "read:jira-work"})

    async with (
        http.AsyncClient(transport=http.MockTransport(handler)) as client,
        Atlassian(auth=strategy(store), http_client=client) as atl,
    ):
        await atl.jira.issues.get("SHOP-12")
    saved = await store.load("tenant")
    assert refreshes == ["rotate", "rotate"]
    assert saved is not None
    assert saved.refresh_token == "refresh-new"
    assert saved.scopes == ("read:jira-work",)


async def test_app_connects_a_tenant_and_reuses_its_site_client() -> None:
    def handler(request: http.Request) -> http.Response:
        if request.url.host == "auth.atlassian.com":
            return http.Response(
                200, json={**PAIR, "scope": "read:jira-work read:page:confluence"}
            )
        assert request.headers["Authorization"] == "Bearer access-new"
        if request.url.path == "/oauth/token/accessible-resources":
            site = {"id": "abc", "name": "Shop", "url": "https://shop.atlassian.net"}
            return http.Response(
                200,
                json=[
                    {**site, "scopes": ["read:jira-work"]},
                    {**site, "scopes": ["read:page:confluence", "read:jira-work"]},
                ],
            )
        assert request.url.path == "/ex/jira/abc/rest/api/3/issue/SHOP-12"
        return http.Response(200, json=fixture("jira/issue"))

    store = InMemoryTokenStore()
    async with (
        http.AsyncClient(transport=http.MockTransport(handler)) as client,
        OAuthApp(
            client_id="app",
            client_secret="secret",
            token_store=store,
            http_client=client,
        ) as app,
    ):
        consent = parse_qs(
            urlsplit(app.authorization_url(CALLBACK, ["read:jira-work"], "s")).query
        )
        assert consent["client_id"] == ["app"]
        before = app.site("tenant", "abc")
        sites = await app.connect("tenant", "123", redirect_uri=CALLBACK)
        assert [(s.cloud_id, s.scopes) for s in sites] == [
            ("abc", ["read:jira-work", "read:page:confluence"])
        ]
        atl = app.site("tenant", "abc", url=sites[0].url)
        assert atl is app.site("tenant", "abc")
        assert atl is not before
        assert (await atl.jira.issues.get("SHOP-12")).key == "SHOP-12"
        assert (
            atl.jira.issues.web_url("SHOP-12")
            == "https://shop.atlassian.net/browse/SHOP-12"
        )
        assert not client.is_closed
    saved = await store.load("tenant")
    assert saved is not None
    assert saved.scopes == ("read:jira-work", "read:page:confluence")
