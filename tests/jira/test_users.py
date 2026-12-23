import pytest

from atlassify import Atlassian
from tests.conftest import Server

pytestmark = pytest.mark.anyio


async def test_myself(atl: Atlassian, server: Server) -> None:
    server.queue(
        {"accountId": "abc", "displayName": "Dev", "emailAddress": "dev@example.test"}
    )
    user = await atl.jira.users.myself()
    assert (user.account_id, user.display_name, user.email_address) == (
        "abc",
        "Dev",
        "dev@example.test",
    )
    assert server.routes == [("GET", "/rest/api/3/myself")]


async def test_assignable_users(atl: Atlassian, server: Server) -> None:
    server.queue(
        [
            {"accountId": "abc", "displayName": "Dev"},
            {"accountId": "x", "active": False},
        ]
    )
    users = await atl.jira.users.assignable("SHOP", "de", limit=5)
    assert [(u.account_id, u.active) for u in users] == [("abc", True), ("x", False)]
    assert server.routes == [("GET", "/rest/api/3/user/assignable/search")]
    assert dict(server.requests[0].url.params) == {
        "project": "SHOP",
        "query": "de",
        "maxResults": "5",
    }
