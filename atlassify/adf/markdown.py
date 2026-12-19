"""Convert CommonMark with tables and strikethrough to an ADF document."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode
from pydantic import JsonValue

from . import nodes as n

# smelt: ignore-next[complexity/excess-private-definitions] -- One converter per Markdown node.
type _Json = dict[str, str | Mapping[str, JsonValue] | list[_Json]]

_PARSER = MarkdownIt("commonmark")
_PARSER.enable(["table", "strikethrough"])
_MARKS = {"strong": "strong", "em": "em", "s": "strike"}
_NESTED = frozenset({"paragraph", "bulletList", "orderedList", "codeBlock", "mediaSingle"})
_TOP = _NESTED | {"heading", "rule", "blockquote", "table"}
_LISTS = ("bulletList", "orderedList")
_SPANS = frozenset({"inline", "image", "link", *_MARKS})
_BREAKS = ("<br>", "<br/>", "<br />")


def from_markdown(source: str, *, media: Mapping[str, n.MediaSingle] | None = None) -> n.Doc:
    """Build a document from Markdown.

    An image becomes its own block: the node in ``media`` registered under its source, an
    external image for an http(s) URL, and otherwise its alt text.
    """
    tree = SyntaxTreeNode(_PARSER.parse(source))
    converter = _Converter(media if media is not None else {})
    content = converter.blocks(tree.children, _TOP)
    return n.Doc.model_validate({"type": "doc", "version": 1, "content": content})


def image_sources(source: str) -> list[str]:
    """List the image targets in Markdown, so a caller can prepare media nodes for them."""
    tree = SyntaxTreeNode(_PARSER.parse(source))
    return [str(node.attrs.get("src", "")) for node in tree.walk() if node.type == "image"]


def _code_block(_: object, node: SyntaxTreeNode) -> list[_Json]:
    block: _Json = {"type": "codeBlock", "content": _text(node.content.removesuffix("\n"))}
    language = node.info.split()[0] if node.info.strip() else ""
    if language:
        block["attrs"] = {"language": language}
    return [block]


def _html_block(_: object, node: SyntaxTreeNode) -> list[_Json]:
    return [_paragraph(_text(node.content.strip()))]


def _ignored(node: SyntaxTreeNode, marks: tuple[_Json, ...]) -> list[_Json]:
    return _text(_plain(node), marks)


def _plain(node: SyntaxTreeNode) -> str:
    if node.type in ("softbreak", "hardbreak"):
        return " "
    if not node.children:
        return node.content
    parts = [_plain(child) for child in node.children]
    if node.type in _SPANS:
        return "".join(parts)
    return " ".join(part.strip() for part in parts if part.strip())


def _plain_text(node: SyntaxTreeNode, marks: tuple[_Json, ...]) -> list[_Json]:
    return _text(node.content, marks)


def _soft_break(node: SyntaxTreeNode, marks: tuple[_Json, ...]) -> list[_Json]:
    return _text(" ", marks)


def _code(node: SyntaxTreeNode, marks: tuple[_Json, ...]) -> list[_Json]:
    # ADF allows only a link next to the code mark.
    links = [mark for mark in marks if mark["type"] == "link"]
    return _text(node.content, [{"type": "code"}, *links])


def _text(value: str, marks: Sequence[_Json] = ()) -> list[_Json]:
    if not value:
        return []
    node: _Json = {"type": "text", "text": value}
    if marks:
        node["marks"] = list(marks)
    return [node]


def _paragraph(content: list[_Json]) -> _Json:
    return {"type": "paragraph", "content": content}


@dataclass(frozen=True, slots=True)
class _Converter:
    media: Mapping[str, n.MediaSingle]

    def blocks(self, nodes: Sequence[SyntaxTreeNode], allowed: frozenset[str]) -> list[_Json]:
        """Convert sibling blocks, degrading the ones this container cannot hold to text."""
        result: list[_Json] = []
        for node in nodes:
            convert = _BLOCKS.get(node.type)
            converted = convert(self, node) if convert is not None else []
            if any(block["type"] not in allowed for block in converted):
                converted = [_paragraph(_text(_plain(node).strip()))]
            result.extend(block for block in converted if block != _paragraph([]))
        return result

    def paragraph(self, node: SyntaxTreeNode) -> list[_Json]:
        inline = node.children[0] if node.children else node
        images = [child for child in inline.walk() if child.type == "image"]
        figures = [self._figure(image) for image in images]
        shown = [figure for figure in figures if figure is not None]
        return [_paragraph(self.inline(inline.children, skip=bool(shown))), *shown]

    def _figure(self, image: SyntaxTreeNode) -> _Json | None:
        source = str(image.attrs.get("src", ""))
        if source in self.media:
            return cast("_Json", self.media[source].model_dump())
        if not source.startswith(("http://", "https://")):
            return None
        attrs = {"type": "external", "url": source}
        alt = _plain(image).strip()
        if alt:
            attrs["alt"] = alt
        return {
            "type": "mediaSingle",
            "attrs": {"layout": "center"},
            "content": [{"type": "media", "attrs": attrs}],
        }

    def inline(
        self, nodes: Sequence[SyntaxTreeNode], marks: tuple[_Json, ...] = (), *, skip: bool = False
    ) -> list[_Json]:
        """Convert inline nodes. With skip, images that became blocks leave no alt text."""
        result: list[_Json] = []
        for node in nodes:
            if node.type in _MARKS:
                mark: _Json = {"type": _MARKS[node.type]}
                extra = () if mark in marks else (mark,)
                result += self.inline(node.children, (*marks, *extra), skip=skip)
            elif node.type == "link":
                result += self.inline(node.children, self._linked(node, marks), skip=skip)
            elif node.type == "image":
                shown = skip and self._figure(node) is not None
                result += [] if shown else _text(_plain(node) or "image", marks)
            else:
                result += _INLINE.get(node.type, _ignored)(node, marks)
        return result

    def _linked(self, node: SyntaxTreeNode, marks: tuple[_Json, ...]) -> tuple[_Json, ...]:
        href = str(node.attrs.get("href", ""))
        if not href or any(mark["type"] == "link" for mark in marks):
            return marks
        return (*marks, {"type": "link", "attrs": {"href": href}})

    def heading(self, node: SyntaxTreeNode) -> list[_Json]:
        level = int(node.tag[1:])
        content = self.inline(node.children[0].children) if node.children else []
        return [{"type": "heading", "attrs": {"level": level}, "content": content}]

    def bullet_list(self, node: SyntaxTreeNode) -> list[_Json]:
        return [{"type": "bulletList", "content": self._items(node)}]

    def ordered_list(self, node: SyntaxTreeNode) -> list[_Json]:
        order = max(0, int(node.attrs.get("start", 1)))
        return [{"type": "orderedList", "attrs": {"order": order}, "content": self._items(node)}]

    def _items(self, node: SyntaxTreeNode) -> list[_Json]:
        items: list[_Json] = []
        for child in node.children:
            content = self.blocks(child.children, _NESTED)
            # Editors expect text before a nested list.
            if not content or content[0]["type"] in _LISTS:
                content.insert(0, _paragraph([]))
            items.append({"type": "listItem", "content": content})
        return items

    def blockquote(self, node: SyntaxTreeNode) -> list[_Json]:
        content = self.blocks(node.children, _NESTED)
        return [{"type": "blockquote", "content": content}] if content else []

    def table(self, node: SyntaxTreeNode) -> list[_Json]:
        rows: list[_Json] = []
        for section in node.children:
            for row in section.children:
                cells = [self._cell(cell) for cell in row.children]
                rows.append({"type": "tableRow", "content": cells})
        return [{"type": "table", "content": rows}] if rows else []

    def _cell(self, node: SyntaxTreeNode) -> _Json:
        kind = "tableHeader" if node.type == "th" else "tableCell"
        content = self.inline(node.children[0].children) if node.children else []
        return {"type": kind, "content": [_paragraph(content)]}


def _rule(_: object, node: SyntaxTreeNode) -> list[_Json]:
    return [{"type": "rule"}]


def _html(node: SyntaxTreeNode, marks: tuple[_Json, ...]) -> list[_Json]:
    return _hard_break(node, marks) if node.content.lower() in _BREAKS else []


def _hard_break(node: SyntaxTreeNode, marks: tuple[_Json, ...]) -> list[_Json]:
    return [{"type": "hardBreak"}]


_BLOCKS: dict[str, Callable[[_Converter, SyntaxTreeNode], list[_Json]]] = {
    "paragraph": _Converter.paragraph,
    "heading": _Converter.heading,
    "bullet_list": _Converter.bullet_list,
    "ordered_list": _Converter.ordered_list,
    "blockquote": _Converter.blockquote,
    "table": _Converter.table,
    "fence": _code_block,
    "code_block": _code_block,
    "hr": _rule,
    "html_block": _html_block,
}
_INLINE: dict[str, Callable[[SyntaxTreeNode, tuple[_Json, ...]], list[_Json]]] = {
    "text": _plain_text,
    "softbreak": _soft_break,
    "hardbreak": _hard_break,
    "code_inline": _code,
    "html_inline": _html,
}
