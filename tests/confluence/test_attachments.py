from pathlib import Path

import pytest

from atlassify import Atlassian, Upload
from atlassify.confluence import Attachment
from tests.conftest import Server

pytestmark = pytest.mark.anyio


async def test_upload_replaces_files_with_the_same_name(
    atl: Atlassian, server: Server, attachment: Path
) -> None:
    server.queue("confluence/attachments")
    results = await atl.confluence.attachments.upload(
        "12", [attachment, Upload("a.png", b"png")]
    )
    assert results[0].id == "att333"
    assert server.routes == [("PUT", "/wiki/rest/api/content/12/child/attachment")]
    request = server.requests[0]
    assert request.headers["X-Atlassian-Token"] == "nocheck"
    assert b'name="file"; filename="log.txt"' in request.content
    assert b'name="file"; filename="a.png"' in request.content
    assert b'name="minorEdit"' in request.content
    assert b"hello" in request.content


@pytest.mark.parametrize(
    "data",
    [
        {"id": "att1", "title": "shot.png", "extensions": {"fileId": "file-1"}},
        {"id": "att1", "title": "shot.png", "fileId": "file-1"},
    ],
    ids=["nested in extensions", "top level"],
)
async def test_media_node_for_a_page(atl: Atlassian, data: dict[str, object]) -> None:
    node = atl.confluence.attachments.media("12", Attachment.model_validate(data))
    assert node.model_dump()["content"][0]["attrs"] == {
        "type": "file",
        "id": "file-1",
        "collection": "contentId-12",
        "alt": "shot.png",
    }


async def test_media_node_needs_a_file_id(atl: Atlassian) -> None:
    attachment = Attachment.model_validate({"id": "att1", "title": "shot.png"})
    with pytest.raises(ValueError, match="no media file ID"):
        atl.confluence.attachments.media("12", attachment)
