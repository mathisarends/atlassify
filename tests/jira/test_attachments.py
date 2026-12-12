from pathlib import Path

import httpx2 as http
import pytest

from atlassify import Atlassian
from tests.conftest import Server

pytestmark = pytest.mark.anyio


async def test_upload_and_retry(atl: Atlassian, server: Server, attachment: Path) -> None:
    server.queue(http.Response(429, headers={"Retry-After": "0"}), "jira/attachments")
    uploaded = await atl.jira.attachments.upload("SHOP-12", [attachment, attachment])
    assert uploaded[0].filename == "log.txt"
    assert server.routes == [("POST", "/rest/api/3/issue/SHOP-12/attachments")] * 2
    for request in server.requests:
        assert request.headers["X-Atlassian-Token"] == "no-check"
        assert request.headers["Content-Type"].startswith("multipart/form-data")
        assert request.content.count(b'name="file"; filename="log.txt"') == 2
        assert request.content.count(b"hello") == 2
