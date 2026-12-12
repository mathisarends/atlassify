import pytest

from atlassify import Atlassian, BasicTokenAuth, HttpxTransport, JiraClient
from atlassify.core import segment

pytestmark = pytest.mark.anyio


async def test_lifetime() -> None:
    auth = BasicTokenAuth("a", "b")
    async with Atlassian(site="https://example.atlassian.net/", auth=auth) as atl:
        transport = atl.transport
        assert isinstance(transport, HttpxTransport)
        assert atl.jira.transport is atl.confluence.transport is transport
        assert not transport.client.is_closed
        with pytest.raises(ValueError, match="either transport or http_client"):
            JiraClient(auth=auth, transport=transport, http_client=transport.client)
    assert transport.client.is_closed


def test_path_segment() -> None:
    with pytest.raises(ValueError, match="path identifier"):
        segment("..")
    assert segment("a/b") == "a%2Fb"
