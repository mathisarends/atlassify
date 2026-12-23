from pathlib import Path

import httpx2 as http
import pytest

from atlassify import Atlassian, AtlassianError, Upload
from tests.conftest import Server

pytestmark = pytest.mark.anyio
CONTENT = "/rest/api/3/attachment/content/91"
MEDIA = "6e7c7f2c-dd7a-499c-bceb-6f32bfbf30b5"


async def test_upload_and_retry(
    atl: Atlassian, server: Server, attachment: Path
) -> None:
    server.queue(http.Response(429, headers={"Retry-After": "0"}), "jira/attachments")
    uploaded = await atl.jira.attachments.upload("SHOP-12", [attachment, attachment])
    assert uploaded[0].filename == "log.txt"
    assert server.routes == [("POST", "/rest/api/3/issue/SHOP-12/attachments")] * 2
    for request in server.requests:
        assert request.headers["X-Atlassian-Token"] == "no-check"
        assert request.headers["Host"] == "example.atlassian.net"
        assert request.headers["Content-Type"].startswith("multipart/form-data")
        assert request.headers["Content-Length"] == str(len(request.content))
        assert request.extensions["timeout"]["read"] == 300
        assert request.content.count(b'name="file"; filename="log.txt"') == 2
        assert request.content.count(b"hello") == 2


async def test_upload_from_memory(atl: Atlassian, server: Server) -> None:
    server.queue("jira/attachments")
    await atl.jira.attachments.upload("SHOP-12", [Upload("shot.png", b"\x89PNG")])
    content = server.requests[0].content
    assert b'filename="shot.png"\r\nContent-Type: image/png\r\n\r\n\x89PNG' in content


async def test_media_node_from_the_content_redirect(
    atl: Atlassian, server: Server
) -> None:
    target = f"https://api.media.atlassian.com/file/{MEDIA}/binary?token=secret"
    server.queue("jira/attachments", http.Response(303, headers={"Location": target}))
    attachments = atl.jira.attachments
    [uploaded] = await attachments.upload("SHOP-12", [Upload("log.txt", b"hello")])
    node = await attachments.media(uploaded)
    assert node.model_dump()["content"] == [
        {
            "type": "media",
            "attrs": {"type": "file", "id": MEDIA, "collection": "", "alt": "log.txt"},
        }
    ]
    assert server.routes[-1] == ("GET", CONTENT)


async def test_media_node_needs_a_redirect(atl: Atlassian, server: Server) -> None:
    server.queue(http.Response(200, content=b"hello"))
    with pytest.raises(AtlassianError, match="did not reveal the media file") as ctx:
        await atl.jira.attachments.media("91")
    assert ctx.value.url.endswith(CONTENT)


async def test_settings(atl: Atlassian, server: Server) -> None:
    server.queue({"enabled": True, "uploadLimit": 1000000})
    settings = await atl.jira.attachments.settings()
    assert (settings.enabled, settings.upload_limit) == (True, 1000000)
    assert server.routes == [("GET", "/rest/api/3/attachment/meta")]
