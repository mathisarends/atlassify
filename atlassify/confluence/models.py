import json
from typing import Any, Literal

from pydantic import Field, field_validator

from ..adf import Doc
from ..core import RequestModel, ResponseModel, is_json_object

type _PageStatus = Literal["current", "draft"]


class Space(ResponseModel):
    id: str
    key: str
    name: str


class PageCreate(RequestModel):
    space_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    body: Doc
    parent_id: str | None = None
    status: _PageStatus = "current"


class PageUpdate(RequestModel):
    title: str = Field(min_length=1)
    body: Doc
    version: int | None = Field(default=None, ge=1)
    message: str | None = None
    parent_id: str | None = None
    status: _PageStatus = "current"


class Version(ResponseModel):
    number: int
    message: str | None = None


class Page(ResponseModel):
    id: str
    title: str
    space_id: str | None = None
    parent_id: str | None = None
    status: str | None = None
    version: Version | None = None
    body: Doc | dict[str, Any] | None = None

    @field_validator("body", mode="before")
    @classmethod
    def _read_adf(cls, body: object) -> object:
        if is_json_object(body) and "type" not in body:
            envelope = body.get("atlas_doc_format", body)
            if not is_json_object(envelope):
                return None
            value = envelope.get("value")
            return json.loads(value) if isinstance(value, str) else value
        return body

    @property
    def web_path(self) -> str | None:
        """The page's path below the site's ``/wiki`` prefix."""
        links = self.raw.get("_links")
        path = links.get("webui") if is_json_object(links) else None
        return path if isinstance(path, str) and path else None

    @property
    def web_url(self) -> str | None:
        """The page's browser link when Confluence returned its base URL."""
        links = self.raw.get("_links")
        base = links.get("base") if is_json_object(links) else None
        if not isinstance(base, str) or self.web_path is None:
            return None
        return base + self.web_path


class SearchContent(ResponseModel):
    id: str
    type: str | None = None


class SearchResult(ResponseModel):
    title: str
    excerpt: str = ""
    url: str | None = None
    content: SearchContent | None = None


class Attachment(ResponseModel):
    id: str
    title: str
    status: str | None = None

    @property
    def file_id(self) -> str | None:
        """The media file behind the attachment, needed to show it inside a page."""
        extensions = self.raw.get("extensions")
        nested = extensions.get("fileId") if is_json_object(extensions) else None
        value = self.raw.get("fileId") or nested
        return str(value) if value else None
