import re
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from mimetypes import guess_type
from pathlib import Path
from typing import Self, override
from uuid import uuid4

import anyio
import httpx2

_CHUNK = 1 << 20
_UNSAFE = re.compile(r'["\\\x00-\x1f]')


@dataclass(frozen=True, slots=True)
class Upload:
    """A named attachment. A path streams from disk on every attempt, bytes stay in memory."""

    filename: str
    content: bytes | Path
    media_type: str | None = None

    @classmethod
    def from_path(cls, path: str | Path) -> Self:
        path = Path(path)
        return cls(path.name, path)


@dataclass(frozen=True, slots=True)
class _Part:
    head: bytes
    body: bytes | Path
    size: int


class MultipartStream(httpx2.AsyncByteStream):
    """A form body that can be sent again without buffering files in memory."""

    def __init__(self, parts: Sequence[_Part], boundary: str) -> None:
        self._parts = parts
        self._tail = f"--{boundary}--\r\n".encode()
        self.content_type = f"multipart/form-data; boundary={boundary}"
        self.content_length = sum(len(p.head) + p.size + 2 for p in parts) + len(self._tail)

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        for part in self._parts:
            yield part.head
            if isinstance(part.body, bytes):
                yield part.body
            else:
                async with await anyio.open_file(part.body, "rb") as file:
                    while chunk := await file.read(_CHUNK):
                        yield chunk
            yield b"\r\n"
        yield self._tail


def _head(boundary: str, name: str, upload: Upload | None = None) -> bytes:
    lines = [f"--{boundary}", f'Content-Disposition: form-data; name="{_quote(name)}"']
    if upload is not None:
        lines[1] += f'; filename="{_quote(upload.filename)}"'
        media_type = upload.media_type or guess_type(upload.filename)[0]
        lines.append(f"Content-Type: {media_type or 'application/octet-stream'}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


def _quote(value: str) -> str:
    return _UNSAFE.sub(lambda match: f"%{ord(match.group()):02X}", value)


async def multipart(
    uploads: Sequence[str | Path | Upload], fields: Mapping[str, str] | None = None
) -> MultipartStream:
    """Encode text fields followed by one ``file`` part per upload."""
    if isinstance(uploads, str):
        uploads = [uploads]
    if not uploads:
        raise ValueError("Provide at least one attachment")
    boundary = uuid4().hex
    parts: list[_Part] = []
    texts = fields if fields is not None else dict[str, str]()
    for name, value in texts.items():
        body = value.encode()
        parts.append(_Part(_head(boundary, name), body, len(body)))
    for item in uploads:
        upload = item if isinstance(item, Upload) else Upload.from_path(item)
        if isinstance(upload.content, bytes):
            size = len(upload.content)
        else:
            size = (await anyio.Path(upload.content).stat()).st_size
        parts.append(_Part(_head(boundary, "file", upload), upload.content, size))
    return MultipartStream(parts, boundary)
