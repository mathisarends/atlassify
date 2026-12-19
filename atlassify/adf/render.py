"""Render an ADF document as Markdown for readers that cannot display ADF."""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from itertools import chain, groupby
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    JsonValue,
    OnErrorOmit,
    ValidationError,
    ValidatorFunctionWrapHandler,
    WrapValidator,
    field_validator,
)
from pydantic.alias_generators import to_camel

from . import nodes as n

type Json = Mapping[str, JsonValue]

_ALERTS = {"info": "NOTE", "note": "NOTE", "warning": "WARNING", "error": "CAUTION"}
_WRAPS = {"strong": "**", "em": "*", "strike": "~~"}
_LISTS = ("bulletList", "orderedList", "taskList")


def to_markdown(document: n.Doc | Json | None) -> str:
    """Render any ADF document, including nodes this library has no model for."""
    if document is None:
        return ""
    root = _RenderNode.model_validate(document)
    return "\n".join(_spaced(root))


# smelt: ignore-next[complexity/excess-private-definitions] -- One renderer per ADF node.
def _fallback(default: object) -> WrapValidator:
    """Keep the rest of the document when an individual field is malformed."""

    def parse(value: object, validate: ValidatorFunctionWrapHandler) -> object:
        try:
            return validate(value)
        except ValidationError:
            return default

    return WrapValidator(parse)


type _Label = Annotated[str, BeforeValidator(lambda value: "" if value is None else str(value))]
type _Children[T] = Annotated[tuple[OnErrorOmit[T], ...], _fallback(())]


class _Attributes(BaseModel):
    """Read the fields Markdown uses, allowing extensions and incomplete incoming ADF."""

    model_config = ConfigDict(
        from_attributes=True, alias_generator=to_camel, validate_by_name=True, frozen=True
    )

    level: Annotated[int, _fallback(1)] = 1
    order: Annotated[int, _fallback(1)] = 1
    panel_type: _Label = ""
    title: _Label = ""
    state: _Label = ""
    text: _Label = ""
    short_name: _Label = ""
    url: _Label = ""
    href: _Label = ""
    timestamp: _Label = ""
    alt: _Label = ""
    id: _Label = ""
    language: _Label = ""

    @field_validator("level")
    @classmethod
    def _heading_level(cls, level: int) -> int:
        return min(6, max(1, level))


class _RenderNode(BaseModel):
    """A read-only view over both validated nodes and raw Atlassian responses."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    type: _Label = ""
    text: _Label = ""
    attrs: Annotated[_Attributes, _fallback(_Attributes())] = _Attributes()
    content: _Children[Self] = ()
    marks: _Children[Self] = ()

    @property
    def href(self) -> str:
        for mark in self.marks:
            if mark.type == "link":
                return mark.attrs.href
        return ""


def _panel(node: _RenderNode) -> list[str]:
    alert = _ALERTS.get(node.attrs.panel_type, "TIP")
    return [f"> [!{alert}]", *_quote(node)]


def _quote(node: _RenderNode) -> list[str]:
    return [f"> {line}".rstrip() for line in _spaced(node)]


def _expand(node: _RenderNode) -> list[str]:
    title = node.attrs.title.strip()
    lines = _spaced(node)
    return [f"**{title}**", "", *lines] if title else lines


def _spaced(node: _RenderNode) -> list[str]:
    lines: list[str] = []
    for child in node.content:
        block = _block(child)
        if not block:
            continue
        if lines:
            lines.append("")
        lines.extend(block)
    return lines


def _block(node: _RenderNode) -> list[str]:
    render = _BLOCKS.get(node.type)
    if render is not None:
        return render(node)
    return _nested(node) if _is_container(node) else _paragraph(node)


def _numbers(node: _RenderNode) -> list[str]:
    start = node.attrs.order
    return _items(node, lambda index, item: f"{start + index}. ")


def _bullets(node: _RenderNode) -> list[str]:
    return _items(node, lambda index, item: "- ")


def _tasks(node: _RenderNode) -> list[str]:
    def marker(index: int, item: _RenderNode) -> str:
        return "- [x] " if item.attrs.state == "DONE" else "- [ ] "

    return _items(node, marker)


def _items(node: _RenderNode, markers: Callable[[int, _RenderNode], str]) -> list[str]:
    lines: list[str] = []
    for index, item in enumerate(node.content):
        if item.type in _LISTS:
            lines.extend("  " + line for line in _block(item))
            continue
        marker = markers(index, item)
        body = _nested(item) if _is_container(item) else _paragraph(item)
        indent = " " * len(marker)
        lines.extend((indent if row else marker) + line for row, line in enumerate(body or [""]))
    return lines


def _nested(node: _RenderNode) -> list[str]:
    return list(chain.from_iterable(_block(child) for child in node.content))


def _is_container(node: _RenderNode) -> bool:
    return any(child.type in _BLOCKS for child in node.content)


def _span(node: _RenderNode) -> str:
    render = _SPANS.get(node.type)
    if render is not None:
        return render(node)
    attrs = node.attrs
    return attrs.text or attrs.short_name or attrs.url or _inline(node)


def _paragraph(node: _RenderNode) -> list[str]:
    return _inline(node).split("\n")


def _heading(node: _RenderNode) -> list[str]:
    prefix = "#" * node.attrs.level
    title = _inline(node).replace("\n", " ")
    return [f"{prefix} {title}"]


def _inline(node: _RenderNode) -> str:
    parts: list[str] = []
    for href, group in groupby(node.content, key=lambda child: child.href):
        text = "".join(_span(child) for child in group)
        parts.append(f"[{text}]({href})" if href else text)
    return "".join(parts)


def _table(node: _RenderNode) -> list[str]:
    if not node.content:
        return []
    rows = [_row(row) for row in node.content]
    if not all(cell.type == "tableHeader" for cell in node.content[0].content):
        rows.insert(0, [""] * len(rows[0]))
    lines = ["| " + " | ".join(row) + " |" for row in rows]
    return [lines[0], "|" + " --- |" * len(rows[0]), *lines[1:]]


def _row(node: _RenderNode) -> list[str]:
    return [_cell(cell) for cell in node.content]


def _cell(node: _RenderNode) -> str:
    lines = [line for line in _spaced(node) if line]
    return "<br>".join(lines).replace("|", r"\|")


def _status(node: _RenderNode) -> str:
    return f"[{node.attrs.text}]"


def _date(node: _RenderNode) -> str:
    timestamp = node.attrs.timestamp
    try:
        return datetime.fromtimestamp(int(timestamp) / 1000, UTC).date().isoformat()
    except (ValueError, OverflowError, OSError):
        return timestamp


def _media_block(node: _RenderNode) -> list[str]:
    return [_media(child) for child in node.content if child.type == "media"]


def _media(node: _RenderNode) -> str:
    attrs = node.attrs
    target = attrs.url or f"attachment:{attrs.id}"
    return f"![{attrs.alt}]({target})"


def _code_block(node: _RenderNode) -> list[str]:
    text = "".join(child.text for child in node.content)
    return [f"```{node.attrs.language}", *text.split("\n"), "```"]


def _marked(node: _RenderNode) -> str:
    text = node.text
    kinds = {mark.type for mark in node.marks}
    if "code" in kinds:
        return f"`{text}`"
    core = text.strip()
    if not core:
        return text
    for kind, wrap in _WRAPS.items():
        if kind in kinds:
            core = f"{wrap}{core}{wrap}"
    lead = text[: len(text) - len(text.lstrip())]
    return lead + core + text[len(text.rstrip()) :]


def _break(node: _RenderNode) -> str:
    return "\n"


def _rule(node: _RenderNode) -> list[str]:
    return ["---"]


_SPANS: dict[str, Callable[[_RenderNode], str]] = {
    "text": _marked,
    "hardBreak": _break,
    "status": _status,
    "date": _date,
    "media": _media,
    "mediaInline": _media,
}
_BLOCKS: dict[str, Callable[[_RenderNode], list[str]]] = {
    "paragraph": _paragraph,
    "heading": _heading,
    "bulletList": _bullets,
    "orderedList": _numbers,
    "blockquote": _quote,
    "codeBlock": _code_block,
    "rule": _rule,
    "panel": _panel,
    "expand": _expand,
    "nestedExpand": _expand,
    "table": _table,
    "taskList": _tasks,
    "decisionList": _bullets,
    "mediaSingle": _media_block,
    "mediaGroup": _media_block,
}
