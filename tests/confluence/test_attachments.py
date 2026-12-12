from pathlib import Path

import pytest

from atlassify import Atlassian
from tests.conftest import Server

pytestmark = pytest.mark.anyio


async def test_attachments(atl: Atlassian, server: Server, attachment: Path) -> None:
    server.queue("confluence/attachments")
    results = await atl.confluence.attachments.upload("12", [attachment])
    assert results[0].id == "att333"
    assert server.routes == [("POST", "/wiki/rest/api/content/12/child/attachment")]
    request = server.requests[0]
    assert request.headers["X-Atlassian-Token"] == "nocheck"
    assert b'name="file"; filename="log.txt"' in request.content
    assert b'name="minorEdit"' in request.content
    assert b"hello" in request.content
