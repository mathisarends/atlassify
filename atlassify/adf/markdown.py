from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode

from . import builder, nodes as n

_PARSER = MarkdownIt("commonmark")
_PARSER.enable(["table", "strikethrough"])
_MARKS = {"strong": n.Strong, "em": n.Em, "s": n.Strike}
_SPANS = frozenset({"inline", "image", "link", *_MARKS})
_BREAKS = ("<br>", "<br/>", "<br />")


def from_markdown(source: str, *, media: Mapping[str, n.MediaSingle] = {}) -> n.Doc:
    tree = SyntaxTreeNode(_PARSER.parse(source))
    converter = _Converter(media)
    return n.Doc(content=list(converter.blocks(tree)))


def image_sources(source: str) -> list[str]:
    tree = SyntaxTreeNode(_PARSER.parse(source))
    return [
        str(node.attrs.get("src", "")) for node in tree.walk() if node.type == "image"
    ]


@dataclass(frozen=True, slots=True)
class _Converter:
    media: Mapping[str, n.MediaSingle]

    def blocks(self, tree: SyntaxTreeNode) -> Iterator[n.Block]:
        for node in tree.children:
            match node.type:
                case "heading":
                    level = int(node.tag[1:])
                    yield builder.h(level, *self._inline(node))
                case "hr":
                    yield n.Rule()
                case "blockquote":
                    content = self._nested(node)
                    if content:
                        yield n.Blockquote(content=content)
                case "table":
                    rows = self._rows(node)
                    if rows:
                        yield n.Table(content=rows)
                case _:
                    yield from self._list_blocks(node)

    def _rows(self, table: SyntaxTreeNode) -> list[n.TableRow]:
        rows: list[n.TableRow] = []
        for section in table.children:
            for row in section.children:
                cells = [self._cell(cell) for cell in row.children]
                rows.append(n.TableRow(content=cells))
        return rows

    def _cell(self, node: SyntaxTreeNode) -> n.TableHeader | n.TableCell:
        paragraph = n.Paragraph(content=self._inline(node))
        if node.type == "th":
            return builder.th(paragraph)
        return builder.td(paragraph)

    def _nested(self, parent: SyntaxTreeNode) -> list[n.ListBlock]:
        content: list[n.ListBlock] = []
        for node in parent.children:
            content.extend(self._list_blocks(node))
        return content

    def _list_blocks(self, node: SyntaxTreeNode) -> Iterator[n.ListBlock]:
        match node.type:
            case "paragraph":
                figures: list[n.MediaSingle] = []
                content = self._inline(node, figures=figures)
                if content:
                    yield n.Paragraph(content=content)
                yield from figures
            case "bullet_list":
                yield n.BulletList(content=self._items(node))
            case "ordered_list":
                start = max(0, int(node.attrs.get("start", 1)))
                yield n.OrderedList(
                    attrs=n.OrderAttrs(order=start), content=self._items(node)
                )
            case "fence" | "code_block":
                language = node.info.split()[0] if node.info.strip() else None
                yield builder.code_block(node.content.removesuffix("\n"), language)
            case _:
                text = _plain(node).strip()
                if text:
                    yield builder.p(text)

    def _items(self, node: SyntaxTreeNode) -> list[n.ListItem]:
        items: list[n.ListItem] = []
        for child in node.children:
            content = self._nested(child)
            lacks_leading_text = not content or isinstance(
                content[0], (n.BulletList, n.OrderedList)
            )
            if lacks_leading_text:
                content.insert(0, n.Paragraph())
            items.append(n.ListItem(content=content))
        return items

    def _inline(
        self,
        parent: SyntaxTreeNode,
        marks: tuple[n.Mark, ...] = (),
        *,
        figures: list[n.MediaSingle] | None = None,
    ) -> list[n.Inline]:
        result: list[n.Inline] = []
        for node in parent.children:
            if node.type in _MARKS or node.type in ("inline", "link"):
                nested = _with_mark(node, marks)
                result.extend(self._inline(node, nested, figures=figures))
            elif node.type == "image":
                if figures is not None and (figure := self._figure(node)) is not None:
                    figures.append(figure)
                else:
                    result.append(builder.text(_plain(node) or "image", *marks))
            else:
                leaf = _leaf(node, marks)
                if leaf is not None:
                    result.append(leaf)
        return result

    def _figure(self, image: SyntaxTreeNode) -> n.MediaSingle | None:
        source = str(image.attrs.get("src", ""))
        if source in self.media:
            return self.media[source].model_copy(deep=True)
        if source.startswith(("http://", "https://")):
            return builder.image(source, alt=_plain(image).strip() or None)
        return None


def _with_mark(node: SyntaxTreeNode, marks: tuple[n.Mark, ...]) -> tuple[n.Mark, ...]:
    if node.type == "link":
        href = str(node.attrs.get("href", ""))
        if not href or any(isinstance(mark, n.Link) for mark in marks):
            return marks
        return (*marks, n.Link(attrs=n.LinkAttrs(href=href)))
    if node.type in _MARKS:
        mark = _MARKS[node.type]()
        if mark not in marks:
            return (*marks, mark)
    return marks


def _leaf(node: SyntaxTreeNode, marks: tuple[n.Mark, ...]) -> n.Inline | None:
    match node.type:
        case "hardbreak":
            return n.HardBreak()
        case "html_inline":
            return n.HardBreak() if node.content.lower() in _BREAKS else None
        case "softbreak":
            return builder.text(" ", *marks)
        case "code_inline":
            allowed_with_code = [mark for mark in marks if isinstance(mark, n.Link)]
            return (
                builder.text(node.content, n.Code(), *allowed_with_code)
                if node.content
                else None
            )
        case _:
            text = _plain(node)
            return builder.text(text, *marks) if text else None


def _plain(node: SyntaxTreeNode) -> str:
    if node.type in ("softbreak", "hardbreak"):
        return " "
    if not node.children:
        return node.content
    parts = [_plain(child) for child in node.children]
    if node.type in _SPANS:
        return "".join(parts)
    return " ".join(part.strip() for part in parts if part.strip())
