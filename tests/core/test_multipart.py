from pathlib import Path

import anyio
import pytest

from atlassify import Upload
from atlassify.core.multipart import MultipartStream, multipart

pytestmark = pytest.mark.anyio


async def read(stream: MultipartStream) -> bytes:
    return b"".join([chunk async for chunk in stream])


async def test_parts_headers_and_declared_length(attachment: Path) -> None:
    stream = await multipart(
        [
            attachment,
            Upload('shot "1".png', b"\x89PNG"),
            Upload("clip.bin", b"v", "video/mp4"),
        ],
        {"minorEdit": "true"},
    )
    body = await read(stream)
    boundary = stream.content_type.removeprefix("multipart/form-data; boundary=")
    assert len(body) == stream.content_length
    assert body.startswith(
        f'--{boundary}\r\nContent-Disposition: form-data; name="minorEdit"'.encode()
    )
    assert b'name="minorEdit"\r\n\r\ntrue\r\n' in body
    assert (
        b'name="file"; filename="log.txt"\r\nContent-Type: text/plain\r\n\r\nhello\r\n'
        in body
    )
    assert (
        b'filename="shot %221%22.png"\r\nContent-Type: image/png\r\n\r\n\x89PNG' in body
    )
    assert b'filename="clip.bin"\r\nContent-Type: video/mp4\r\n\r\nv' in body
    assert body.endswith(f"--{boundary}--\r\n".encode())


async def test_a_path_streams_from_disk_on_every_attempt(attachment: Path) -> None:
    stream = await multipart(str(attachment))
    assert b"hello" in await read(stream)
    await anyio.Path(attachment).write_bytes(b"HELLO")
    assert b"HELLO" in await read(stream)


async def test_an_empty_batch_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least one attachment"):
        await multipart([])
