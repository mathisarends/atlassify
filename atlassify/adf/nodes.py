from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator


class MarkType(StrEnum):
    STRONG = "strong"
    EM = "em"
    CODE = "code"
    STRIKE = "strike"
    UNDERLINE = "underline"
    LINK = "link"


class NodeType(StrEnum):
    TEXT = "text"
    HARD_BREAK = "hardBreak"
    MENTION = "mention"
    STATUS = "status"
    INLINE_CARD = "inlineCard"
    PARAGRAPH = "paragraph"
    HEADING = "heading"
    CODE_BLOCK = "codeBlock"
    LIST_ITEM = "listItem"
    BULLET_LIST = "bulletList"
    ORDERED_LIST = "orderedList"
    MEDIA = "media"
    MEDIA_SINGLE = "mediaSingle"
    BLOCKQUOTE = "blockquote"
    RULE = "rule"
    PANEL = "panel"
    TABLE_HEADER = "tableHeader"
    TABLE_CELL = "tableCell"
    TABLE_ROW = "tableRow"
    TABLE = "table"
    EXPAND = "expand"
    DOC = "doc"


class MediaSource(StrEnum):
    FILE = "file"
    EXTERNAL = "external"


class Node(BaseModel):
    model_config = ConfigDict(
        extra="forbid", serialize_by_alias=True, validate_by_name=True
    )


class Strong(Node):
    type: Literal[MarkType.STRONG] = MarkType.STRONG


class Em(Node):
    type: Literal[MarkType.EM] = MarkType.EM


class Code(Node):
    type: Literal[MarkType.CODE] = MarkType.CODE


class Strike(Node):
    type: Literal[MarkType.STRIKE] = MarkType.STRIKE


class Underline(Node):
    type: Literal[MarkType.UNDERLINE] = MarkType.UNDERLINE


class LinkAttrs(Node):
    href: str = Field(min_length=1)


class Link(Node):
    type: Literal[MarkType.LINK] = MarkType.LINK
    attrs: LinkAttrs


type Mark = Annotated[
    Strong | Em | Code | Strike | Underline | Link, Field(discriminator="type")
]


class Text(Node):
    type: Literal[NodeType.TEXT] = NodeType.TEXT
    text: str = Field(min_length=1)
    marks: list[Mark] = Field(
        default_factory=list[Mark], exclude_if=lambda marks: not marks
    )


class HardBreak(Node):
    type: Literal[NodeType.HARD_BREAK] = NodeType.HARD_BREAK


class MentionAttrs(Node):
    id: str = Field(min_length=1)
    text: str | None = Field(default=None, exclude_if=lambda value: value is None)


class Mention(Node):
    type: Literal[NodeType.MENTION] = NodeType.MENTION
    attrs: MentionAttrs


type Color = Literal["neutral", "purple", "blue", "red", "yellow", "green"]


class StatusAttrs(Node):
    text: str = Field(min_length=1)
    color: Color


class Status(Node):
    type: Literal[NodeType.STATUS] = NodeType.STATUS
    attrs: StatusAttrs


class CardAttrs(Node):
    url: str = Field(min_length=1)


class InlineCard(Node):
    type: Literal[NodeType.INLINE_CARD] = NodeType.INLINE_CARD
    attrs: CardAttrs


type Inline = Annotated[
    Text | HardBreak | Mention | Status | InlineCard, Field(discriminator="type")
]


class Paragraph(Node):
    type: Literal[NodeType.PARAGRAPH] = NodeType.PARAGRAPH
    content: list[Inline] = Field(default_factory=list[Inline])


class HeadingAttrs(Node):
    level: int = Field(ge=1, le=6)


class Heading(Node):
    type: Literal[NodeType.HEADING] = NodeType.HEADING
    attrs: HeadingAttrs
    content: list[Inline] = Field(default_factory=list[Inline])


class CodeAttrs(Node):
    language: str


class CodeBlock(Node):
    type: Literal[NodeType.CODE_BLOCK] = NodeType.CODE_BLOCK
    attrs: CodeAttrs | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    content: list[Text] = Field(default_factory=list[Text])

    @field_validator("content")
    @classmethod
    def _no_marks(cls, content: list[Text]) -> list[Text]:
        if any(node.marks for node in content):
            raise ValueError("Code blocks accept unmarked text only")
        return content


type ListBlock = Annotated[
    Paragraph | BulletList | OrderedList | CodeBlock | MediaSingle,
    Field(discriminator="type"),
]


class ListItem(Node):
    type: Literal[NodeType.LIST_ITEM] = NodeType.LIST_ITEM
    content: list[ListBlock] = Field(min_length=1)


class BulletList(Node):
    type: Literal[NodeType.BULLET_LIST] = NodeType.BULLET_LIST
    content: list[ListItem] = Field(min_length=1)


class OrderAttrs(Node):
    order: int = Field(ge=0)


class OrderedList(Node):
    type: Literal[NodeType.ORDERED_LIST] = NodeType.ORDERED_LIST
    attrs: OrderAttrs | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    content: list[ListItem] = Field(min_length=1)


def _unset(value: object) -> bool:
    return value is None


class FileMediaAttrs(Node):
    type: Literal[MediaSource.FILE] = MediaSource.FILE
    id: str = Field(min_length=1)
    collection: str = Field(
        default="", description="Empty for Jira, `contentId-<page id>` for Confluence."
    )
    alt: str | None = Field(default=None, exclude_if=_unset)
    width: int | None = Field(default=None, exclude_if=_unset)
    height: int | None = Field(default=None, exclude_if=_unset)


class ExternalMediaAttrs(Node):
    type: Literal[MediaSource.EXTERNAL] = MediaSource.EXTERNAL
    url: str = Field(min_length=1)
    alt: str | None = Field(default=None, exclude_if=_unset)
    width: int | None = Field(default=None, exclude_if=_unset)
    height: int | None = Field(default=None, exclude_if=_unset)


class Media(Node):
    type: Literal[NodeType.MEDIA] = NodeType.MEDIA
    attrs: Annotated[FileMediaAttrs | ExternalMediaAttrs, Field(discriminator="type")]


type MediaLayout = Literal[
    "center",
    "wide",
    "full-width",
    "wrap-left",
    "wrap-right",
    "align-start",
    "align-end",
]


class MediaSingleAttrs(Node):
    layout: MediaLayout = "center"


class MediaSingle(Node):
    model_config = ConfigDict(
        json_schema_extra={
            "description": "One image, video or other file shown inline."
        }
    )

    type: Literal[NodeType.MEDIA_SINGLE] = NodeType.MEDIA_SINGLE
    attrs: MediaSingleAttrs = Field(default_factory=MediaSingleAttrs)
    content: list[Media] = Field(min_length=1, max_length=1)


class Blockquote(Node):
    type: Literal[NodeType.BLOCKQUOTE] = NodeType.BLOCKQUOTE
    content: list[ListBlock] = Field(min_length=1)


class Rule(Node):
    type: Literal[NodeType.RULE] = NodeType.RULE


type PanelType = Literal["info", "note", "warning", "error", "success"]


class PanelAttrs(Node):
    panel_type: PanelType = Field(alias="panelType")


type PanelBlock = Annotated[ListBlock | Heading | Rule, Field(discriminator="type")]


class Panel(Node):
    type: Literal[NodeType.PANEL] = NodeType.PANEL
    attrs: PanelAttrs
    content: list[PanelBlock] = Field(min_length=1)


type CellBlock = Annotated[PanelBlock | Panel | Blockquote, Field(discriminator="type")]


class TableHeader(Node):
    type: Literal[NodeType.TABLE_HEADER] = NodeType.TABLE_HEADER
    content: list[CellBlock] = Field(min_length=1)


class TableCell(Node):
    type: Literal[NodeType.TABLE_CELL] = NodeType.TABLE_CELL
    content: list[CellBlock] = Field(min_length=1)


class TableRow(Node):
    type: Literal[NodeType.TABLE_ROW] = NodeType.TABLE_ROW
    content: list[Annotated[TableHeader | TableCell, Field(discriminator="type")]] = (
        Field(min_length=1)
    )


class Table(Node):
    type: Literal[NodeType.TABLE] = NodeType.TABLE
    content: list[TableRow] = Field(min_length=1)


class ExpandAttrs(Node):
    title: str


type ExpandBlock = Annotated[CellBlock | Table, Field(discriminator="type")]


class Expand(Node):
    type: Literal[NodeType.EXPAND] = NodeType.EXPAND
    attrs: ExpandAttrs
    content: list[ExpandBlock] = Field(min_length=1)


type Block = Annotated[ExpandBlock | Expand, Field(discriminator="type")]


class Doc(Node):
    type: Literal[NodeType.DOC] = NodeType.DOC
    version: Literal[1] = 1
    content: list[Block]

    def to_json_string(self) -> str:
        return self.model_dump_json()


type IncomingDoc = Annotated[
    Doc | dict[str, JsonValue], Field(union_mode="left_to_right")
]
