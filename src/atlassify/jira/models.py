from typing import Annotated, Any

from pydantic import AliasChoices, Field

from ..adf import Doc
from ..core.models import RequestModel, ResponseModel

type NonEmpty = Annotated[str, Field(min_length=1)]


class IssueCreate(RequestModel):
    project: NonEmpty
    issue_type: NonEmpty
    summary: NonEmpty
    description: Doc | None = None
    labels: list[str] = Field(default_factory=list)
    priority: str | None = None
    assignee_account_id: str | None = None
    parent: str | None = None
    custom_fields: dict[str, Any] = Field(default_factory=dict)


class IssueUpdate(RequestModel):
    """Omit unchanged fields. Explicit null clears a nullable Jira field."""

    summary: NonEmpty | None = None
    description: Doc | None = None
    labels: list[str] | None = None
    priority: str | None = None
    assignee_account_id: str | None = None
    parent: str | None = None
    custom_fields: dict[str, Any] = Field(default_factory=dict)


class IssueType(ResponseModel):
    id: str
    name: str
    subtask: bool = False


class FieldSchema(ResponseModel):
    type: str
    items: str | None = None
    custom: str | None = None


class FieldMeta(ResponseModel):
    field_id: str = Field(validation_alias=AliasChoices("fieldId", "key", "id"))
    name: str
    required: bool = False
    has_default_value: bool = False
    allowed_values: list[Any] | None = None
    field_schema: FieldSchema | None = Field(default=None, alias="schema")


class IssueRef(ResponseModel):
    id: str
    key: str
    url: str = Field(validation_alias=AliasChoices("self", "url"))


class Project(ResponseModel):
    key: str
    id: str | None = None


class User(ResponseModel):
    account_id: str
    display_name: str | None = None


class NamedValue(ResponseModel):
    name: str
    id: str | None = None


class IssueFields(ResponseModel):
    summary: str | None = None
    description: Doc | dict[str, Any] | None = None
    labels: list[str] = Field(default_factory=list)
    priority: NamedValue | None = None
    assignee: User | None = None
    status: NamedValue | None = None
    project: Project | None = None
    issue_type: IssueType | None = Field(default=None, alias="issuetype")
    parent: IssueRef | None = None


class Issue(IssueRef):
    fields: IssueFields = Field(default_factory=IssueFields)


class CreateResult(ResponseModel):
    issue: IssueRef
    created: bool


class Comment(ResponseModel):
    id: str
    body: Doc | dict[str, Any] | None = None


class RemoteLink(ResponseModel):
    id: str
    url: str = Field(alias="self")


class Attachment(ResponseModel):
    id: str
    filename: str
    size: int | None = None
    mime_type: str | None = None
    content: str | None = None
