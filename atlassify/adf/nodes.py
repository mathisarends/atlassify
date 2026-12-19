"""The v0.1 subset of Atlassian Document Format."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True, validate_by_name=True)


class Strong(Node):
    type: Literal["strong"] = "strong"


class Em(Node):
    type: Literal["em"] = "em"


class Code(Node):
    type: Literal["code"] = "code"


class Strike(Node):
    type: Literal["strike"] = "strike"


class Underline(Node):
    type: Literal["underline"] = "underline"


class LinkAttrs(Node):
    href: str = Field(min_length=1)


class Link(Node):
    type: Literal["link"] = "link"
    attrs: LinkAttrs


type Mark = Annotated[Strong | Em | Code | Strike | Underline | Link, Field(discriminator="type")]


class Text(Node):
    type: Literal["text"] = "text"
    text: str = Field(min_length=1)
    marks: list[Mark] = Field(default_factory=list[Mark], exclude_if=lambda marks: not marks)


class HardBreak(Node):
    type: Literal["hardBreak"] = "hardBreak"


class MentionAttrs(Node):
    id: str = Field(min_length=1)
    text: str | None = Field(default=None, exclude_if=lambda value: value is None)


class Mention(Node):
    type: Literal["mention"] = "mention"
    attrs: MentionAttrs


type Color = Literal["neutral", "purple", "blue", "red", "yellow", "green"]


class StatusAttrs(Node):
    text: str = Field(min_length=1)
    color: Color


class Status(Node):
    type: Literal["status"] = "status"
    attrs: StatusAttrs


class CardAttrs(Node):
    url: str = Field(min_length=1)


class InlineCard(Node):
    type: Literal["inlineCard"] = "inlineCard"
    attrs: CardAttrs


type Inline = Annotated[
    Text | HardBreak | Mention | Status | InlineCard, Field(discriminator="type")
]


class Paragraph(Node):
    type: Literal["paragraph"] = "paragraph"
    content: list[Inline] = Field(default_factory=list[Inline])


class HeadingAttrs(Node):
    level: int = Field(ge=1, le=6)


class Heading(Node):
    type: Literal["heading"] = "heading"
    attrs: HeadingAttrs
    content: list[Inline] = Field(default_factory=list[Inline])


class CodeAttrs(Node):
    language: str


class CodeBlock(Node):
    type: Literal["codeBlock"] = "codeBlock"
    attrs: CodeAttrs | None = Field(default=None, exclude_if=lambda value: value is None)
    content: list[Text] = Field(default_factory=list[Text])

    @field_validator("content")
    @classmethod
    def _no_marks(cls, content: list[Text]) -> list[Text]:
        if any(node.marks for node in content):
            raise ValueError("Code blocks accept unmarked text only")
        return content


class ListItem(Node):
    type: Literal["listItem"] = "listItem"
    content: list["ListBlock"] = Field(min_length=1)


class BulletList(Node):
    type: Literal["bulletList"] = "bulletList"
    content: list[ListItem] = Field(min_length=1)


class OrderAttrs(Node):
    order: int = Field(ge=0)


class OrderedList(Node):
    type: Literal["orderedList"] = "orderedList"
    attrs: OrderAttrs | None = Field(default=None, exclude_if=lambda value: value is None)
    content: list[ListItem] = Field(min_length=1)


def _unset(value: object) -> bool:
    return value is None


class FileMediaAttrs(Node):
    """An uploaded file. Jira takes an empty collection, Confluence ``contentId-<page id>``."""

    type: Literal["file"] = "file"
    id: str = Field(min_length=1)
    collection: str = ""
    alt: str | None = Field(default=None, exclude_if=_unset)
    width: int | None = Field(default=None, exclude_if=_unset)
    height: int | None = Field(default=None, exclude_if=_unset)


class ExternalMediaAttrs(Node):
    type: Literal["external"] = "external"
    url: str = Field(min_length=1)
    alt: str | None = Field(default=None, exclude_if=_unset)
    width: int | None = Field(default=None, exclude_if=_unset)
    height: int | None = Field(default=None, exclude_if=_unset)


class Media(Node):
    type: Literal["media"] = "media"
    attrs: Annotated[FileMediaAttrs | ExternalMediaAttrs, Field(discriminator="type")]


type MediaLayout = Literal[
    "center", "wide", "full-width", "wrap-left", "wrap-right", "align-start", "align-end"
]


class MediaSingleAttrs(Node):
    layout: MediaLayout = "center"


class MediaSingle(Node):
    """One image, video or other file shown inline."""

    type: Literal["mediaSingle"] = "mediaSingle"
    attrs: MediaSingleAttrs = Field(default_factory=MediaSingleAttrs)
    content: list[Media] = Field(min_length=1, max_length=1)


type ListBlock = Annotated[
    Paragraph | BulletList | OrderedList | CodeBlock | MediaSingle, Field(discriminator="type")
]


class Blockquote(Node):
    type: Literal["blockquote"] = "blockquote"
    content: list[ListBlock] = Field(min_length=1)


class Rule(Node):
    type: Literal["rule"] = "rule"


type PanelType = Literal["info", "note", "warning", "error", "success"]


class PanelAttrs(Node):
    panel_type: PanelType = Field(alias="panelType")


type PanelBlock = Annotated[ListBlock | Heading | Rule, Field(discriminator="type")]


class Panel(Node):
    type: Literal["panel"] = "panel"
    attrs: PanelAttrs
    content: list[PanelBlock] = Field(min_length=1)


type CellBlock = Annotated[PanelBlock | Panel | Blockquote, Field(discriminator="type")]


class TableHeader(Node):
    type: Literal["tableHeader"] = "tableHeader"
    content: list[CellBlock] = Field(min_length=1)


class TableCell(Node):
    type: Literal["tableCell"] = "tableCell"
    content: list[CellBlock] = Field(min_length=1)


class TableRow(Node):
    type: Literal["tableRow"] = "tableRow"
    content: list[Annotated[TableHeader | TableCell, Field(discriminator="type")]] = Field(
        min_length=1
    )


class Table(Node):
    type: Literal["table"] = "table"
    content: list[TableRow] = Field(min_length=1)


class ExpandAttrs(Node):
    title: str


type ExpandBlock = Annotated[CellBlock | Table, Field(discriminator="type")]


class Expand(Node):
    type: Literal["expand"] = "expand"
    attrs: ExpandAttrs
    content: list[ExpandBlock] = Field(min_length=1)


type Block = Annotated[ExpandBlock | Expand, Field(discriminator="type")]


class Doc(Node):
    type: Literal["doc"] = "doc"
    version: Literal[1] = 1
    content: list[Block]

    def to_json_string(self) -> str:
        return self.model_dump_json()


# Prefer a typed document even when the JSON fallback would also validate.
type IncomingDoc = Annotated[Doc | dict[str, JsonValue], Field(union_mode="left_to_right")]
