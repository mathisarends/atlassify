from datetime import date
from typing import Annotated

from pydantic import AliasChoices, Field, JsonValue

from ..adf import Doc, IncomingDoc
from ..core import RequestModel, ResponseModel, is_json_object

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
    components: list[str] = Field(default_factory=list)
    fix_versions: list[str] = Field(default_factory=list)
    due_date: date | None = None
    custom_fields: dict[str, JsonValue | Doc] = Field(
        default_factory=dict,
        description="Any other field on the create screen, keyed by display name or field ID.",
    )


class IssueUpdate(RequestModel):
    """Omit unchanged fields. Explicit null clears a nullable Jira field."""

    summary: NonEmpty | None = None
    description: Doc | None = None
    labels: list[str] | None = None
    priority: str | None = None
    assignee_account_id: str | None = None
    parent: str | None = None
    components: list[str] | None = None
    fix_versions: list[str] | None = None
    due_date: date | None = None
    custom_fields: dict[str, JsonValue | Doc] = Field(default_factory=dict)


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
    allowed_values: list[JsonValue] | None = None
    field_schema: FieldSchema | None = Field(default=None, alias="schema")

    @property
    def options(self) -> list[str]:
        """Display names of the allowed values, for error messages and tool schemas."""
        return [_label(entry) for entry in self.allowed_values or []]


def _label(entry: object) -> str:
    if not is_json_object(entry):
        return str(entry)
    return str(entry.get("value") or entry.get("name") or entry.get("key") or entry.get("id"))


class IssueRef(ResponseModel):
    id: str
    key: str
    url: str = Field(validation_alias=AliasChoices("self", "url"))


class Project(ResponseModel):
    key: str
    id: str | None = None
    name: str | None = None
    project_type_key: str | None = None


class User(ResponseModel):
    account_id: str
    display_name: str | None = None
    email_address: str | None = None
    active: bool = True


class NamedValue(ResponseModel):
    name: str
    id: str | None = None


class Attachment(ResponseModel):
    id: str
    filename: str
    size: int | None = None
    mime_type: str | None = None
    content: str | None = None


class IssueFields(ResponseModel):
    summary: str | None = None
    description: IncomingDoc | None = None
    labels: list[str] = Field(default_factory=list)
    priority: NamedValue | None = None
    assignee: User | None = None
    status: NamedValue | None = None
    project: Project | None = None
    issue_type: IssueType | None = Field(default=None, alias="issuetype")
    parent: IssueRef | None = None
    reporter: User | None = None
    created: str | None = None
    updated: str | None = None
    attachments: list[Attachment] = Field(default_factory=list[Attachment], alias="attachment")


class Issue(IssueRef):
    fields: IssueFields = Field(default_factory=IssueFields)


class CreateResult(ResponseModel):
    issue: IssueRef
    created: bool


class Comment(ResponseModel):
    id: str
    body: IncomingDoc | None = None
    author: User | None = None
    created: str | None = None


class Transition(ResponseModel):
    id: str
    name: str
    to: NamedValue | None = None

    @property
    def status(self) -> str:
        """The status an issue has after this transition."""
        return self.to.name if self.to is not None else self.name

    def answers(self, wanted: str) -> bool:
        """Whether a transition ID, transition name or target status refers to this one."""
        return wanted == self.id or wanted.casefold() in (
            self.name.casefold(),
            self.status.casefold(),
        )


class LinkType(ResponseModel):
    id: str
    name: str
    inward: str
    outward: str


class RemoteLink(ResponseModel):
    id: str
    url: str = Field(alias="self")


class AttachmentSettings(ResponseModel):
    enabled: bool
    upload_limit: int | None = None
