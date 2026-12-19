"""Render an ADF document as Markdown for readers that cannot display ADF."""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from itertools import chain, groupby
from typing import cast

from pydantic import JsonValue

from . import nodes as n

type Json = Mapping[str, JsonValue]

_ALERTS = {"info": "NOTE", "note": "NOTE", "warning": "WARNING", "error": "CAUTION"}
_WRAPS = {"strong": "**", "em": "*", "strike": "~~"}


def to_markdown(document: n.Doc | Json | None) -> str:
    """Render any ADF document, including nodes this library has no model for."""
    if document is None:
        return ""
    data = document.model_dump() if isinstance(document, n.Doc) else document
    return "\n\n".join("\n".join(lines) for lines in _children(data) if lines)


# smelt: ignore-next[complexity/excess-private-definitions] -- One renderer per ADF node.
def _panel(node: Json) -> list[str]:
    alert = _ALERTS.get(str(_attrs(node).get("panelType")), "TIP")
    return [f"> [!{alert}]", *_quote(node)]


def _quote(node: Json) -> list[str]:
    lines: list[str] = []
    for block in _children(node):
        lines += ([""] if lines else []) + block
    return [f"> {line}".rstrip() for line in lines]


def _expand(node: Json) -> list[str]:
    title = str(_attrs(node).get("title") or "").strip()
    return [*([f"**{title}**", ""] if title else []), *_spaced(node)]


def _spaced(node: Json) -> list[str]:
    lines: list[str] = []
    for block in _children(node):
        lines += ([""] if lines else []) + block
    return lines


def _block(node: Json) -> list[str]:
    render = _BLOCKS.get(str(node.get("type")))
    if render is not None:
        return render(node)
    nested = list(chain.from_iterable(_children(node)))
    return nested if _is_container(node) else _inline(node).split("\n")


def _numbers(node: Json) -> list[str]:
    start = _integer_attr(node, "order")
    return _items(node, lambda index, item: f"{start + index}. ")


def _bullets(node: Json) -> list[str]:
    return _items(node, lambda index, item: "- ")


def _tasks(node: Json) -> list[str]:
    def marker(index: int, item: Json) -> str:
        return "- [x] " if _attrs(item).get("state") == "DONE" else "- [ ] "

    return _items(node, marker)


def _items(node: Json, markers: Callable[[int, Json], str]) -> list[str]:
    lines: list[str] = []
    for index, item in enumerate(_content(node)):
        if str(item.get("type")) in _LISTS:
            lines += ["  " + line for line in _block(item)]
            continue
        marker = markers(index, item)
        body = _nested(item) if _is_container(item) else _inline(item).split("\n")
        indent = " " * len(marker)
        lines += [(indent if row else marker) + line for row, line in enumerate(body or [""])]
    return lines


def _nested(node: Json) -> list[str]:
    return list(chain.from_iterable(_children(node)))


def _children(node: Json) -> list[list[str]]:
    return [_block(child) for child in _content(node)]


def _span(node: Json) -> str:
    kind = str(node.get("type"))
    render = _SPANS.get(kind)
    if render is not None:
        return render(node)
    attrs = _attrs(node)
    label = attrs.get("text") or attrs.get("shortName") or attrs.get("url")
    return str(label) if bool(label) else _inline(node)


def _paragraph(node: Json) -> list[str]:
    return _inline(node).split("\n")


def _heading(node: Json) -> list[str]:
    level = min(6, max(1, _integer_attr(node, "level")))
    return ["#" * level + " " + _inline(node).replace("\n", " ")]


def _inline(node: Json) -> str:
    parts: list[str] = []
    for href, group in groupby(_content(node), _href):
        text = "".join(_span(child) for child in group)
        parts.append(f"[{text}]({href})" if href else text)
    return "".join(parts)


def _table(node: Json) -> list[str]:
    rows = [_row(row) for row in _content(node)]
    if not rows:
        return []
    first = _content(_content(node)[0])
    if not all(str(cell.get("type")) == "tableHeader" for cell in first):
        rows.insert(0, [""] * len(rows[0]))
    lines = ["| " + " | ".join(row) + " |" for row in rows]
    return [lines[0], "|" + " --- |" * len(rows[0]), *lines[1:]]


def _content(node: Json) -> list[Json]:
    return _objects(node.get("content"))


def _href(node: Json) -> str:
    links = [mark for mark in _objects(node.get("marks")) if mark.get("type") == "link"]
    return str(_attrs(links[0]).get("href", "")) if links else ""


def _status(node: Json) -> str:
    return f"[{_attrs(node).get('text', '')}]"


def _date(node: Json) -> str:
    timestamp = _attrs(node).get("timestamp")
    try:
        return datetime.fromtimestamp(int(str(timestamp)) / 1000, UTC).date().isoformat()
    except (ValueError, OverflowError, OSError):
        return str(timestamp or "")


def _media(node: Json) -> str:
    attrs = _attrs(node)
    alt = attrs.get("alt") or ""
    return f"![{alt}]({attrs.get('url') or 'attachment:' + str(attrs.get('id', ''))})"


def _code_block(node: Json) -> list[str]:
    text = "".join(str(child.get("text", "")) for child in _content(node))
    return [f"```{_attrs(node).get('language') or ''}", *text.split("\n"), "```"]


def _integer_attr(node: Json, name: str) -> int:
    value = _attrs(node).get(name)
    try:
        return int(value) if isinstance(value, (int, float, str)) else 1
    except (ValueError, OverflowError):
        return 1


def _attrs(node: Json) -> Json:
    attrs = node.get("attrs")
    return cast("Json", attrs) if isinstance(attrs, Mapping) else dict[str, JsonValue]()


def _objects(value: JsonValue) -> list[Json]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, Mapping)]


def _is_container(node: Json) -> bool:
    return any(str(child.get("type")) in _BLOCKS for child in _content(node))


def _marked(node: Json) -> str:
    text = str(node.get("text", ""))
    kinds = {str(mark.get("type")) for mark in _objects(node.get("marks"))}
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


def _break(node: Json) -> str:
    return "\n"


def _rule(node: Json) -> list[str]:
    return ["---"]


def _row(node: Json) -> list[str]:
    return [_cell(cell) for cell in _content(node)]


def _cell(node: Json) -> str:
    lines = [line for line in _spaced(node) if line]
    return "<br>".join(lines).replace("|", "\\|")


def _media_block(node: Json) -> list[str]:
    return [_media(child) for child in _content(node) if child.get("type") == "media"]


_SPANS: dict[str, Callable[[Json], str]] = {
    "text": _marked,
    "hardBreak": _break,
    "status": _status,
    "date": _date,
    "media": _media,
    "mediaInline": _media,
}
_LISTS = ("bulletList", "orderedList", "taskList")
_BLOCKS: dict[str, Callable[[Json], list[str]]] = {
    "paragraph": _paragraph,
    "heading": _heading,
    "bulletList": _bullets,
    "orderedList": _numbers,
    "taskList": _tasks,
    "decisionList": _bullets,
    "codeBlock": _code_block,
    "blockquote": _quote,
    "panel": _panel,
    "rule": _rule,
    "expand": _expand,
    "nestedExpand": _expand,
    "table": _table,
    "mediaSingle": _media_block,
    "mediaGroup": _media_block,
}
