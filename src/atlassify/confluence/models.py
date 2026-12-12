import json
from typing import Any, Literal

from pydantic import Field, field_validator

from ..adf import Doc
from ..core.models import RequestModel, ResponseModel


class Space(ResponseModel):
    id: str
    key: str
    name: str


class PageCreate(RequestModel):
    space_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    body: Doc
    parent_id: str | None = None
    status: Literal["current", "draft"] = "current"


class PageUpdate(RequestModel):
    title: str = Field(min_length=1)
    body: Doc
    version: int | None = Field(default=None, ge=1)
    message: str | None = None
    parent_id: str | None = None
    status: Literal["current", "draft"] = "current"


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
        if isinstance(body, dict) and "type" not in body:
            envelope = body.get("atlas_doc_format", body)
            if not isinstance(envelope, dict):
                return None
            value = envelope.get("value")
            return json.loads(value) if isinstance(value, str) else value
        return body


class Attachment(ResponseModel):
    id: str
    title: str
    status: str | None = None
