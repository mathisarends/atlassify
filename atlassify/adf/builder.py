from . import nodes as n


def b(value: str) -> n.Text:
    return text(value, n.Strong())


def em(value: str) -> n.Text:
    return text(value, n.Em())


def code(value: str) -> n.Text:
    return text(value, n.Code())


def strike(value: str) -> n.Text:
    return text(value, n.Strike())


def underline(value: str) -> n.Text:
    return text(value, n.Underline())


def link(label: str, url: str) -> n.Text:
    return text(label, n.Link(attrs=n.LinkAttrs(href=url)))


def hard_break() -> n.HardBreak:
    return n.HardBreak()


def mention(account_id: str, display: str | None = None) -> n.Mention:
    return n.Mention(attrs=n.MentionAttrs(id=account_id, text=display))


def status(value: str, color: n.Color = "neutral") -> n.Status:
    return n.Status(attrs=n.StatusAttrs(text=value, color=color))


def inline_card(url: str) -> n.InlineCard:
    return n.InlineCard(attrs=n.CardAttrs(url=url))


def _inline(parts: tuple[str | n.Inline, ...]) -> list[n.Inline]:
    return [_as_inline(part) for part in parts if part != ""]


def _as_inline(part: str | n.Inline) -> n.Inline:
    return text(part) if isinstance(part, str) else part


def p(*parts: str | n.Inline) -> n.Paragraph:
    return n.Paragraph(content=_inline(parts))


def h(level: int, *parts: str | n.Inline) -> n.Heading:
    return n.Heading(attrs=n.HeadingAttrs(level=level), content=_inline(parts))


def code_block(value: str, language: str | None = None) -> n.CodeBlock:
    return n.CodeBlock(
        attrs=n.CodeAttrs(language=language) if language is not None else None,
        content=[text(value)] if value else [],
    )


def text(value: str, *marks: n.Mark) -> n.Text:
    return n.Text(text=value, marks=list(marks))


def rule() -> n.Rule:
    return n.Rule()


def image(url: str, alt: str | None = None) -> n.MediaSingle:
    """Show an image by URL. Atlassian only renders URLs its servers can reach."""
    return n.MediaSingle(content=[n.Media(attrs=n.ExternalMediaAttrs(url=url, alt=alt))])


def media(media_id: str, *, collection: str = "", alt: str | None = None) -> n.MediaSingle:
    """Show an uploaded image or video. The attachment resources return this node for a file."""
    attrs = n.FileMediaAttrs(id=media_id, collection=collection, alt=alt)
    return n.MediaSingle(content=[n.Media(attrs=attrs)])


def li(*blocks: str | n.ListBlock) -> n.ListItem:
    return n.ListItem(content=_blocks(blocks))


def _items(items: tuple[str | n.ListBlock | n.ListItem, ...]) -> list[n.ListItem]:
    return [_as_item(item) for item in items]


def _as_item(item: str | n.ListBlock | n.ListItem) -> n.ListItem:
    return item if isinstance(item, n.ListItem) else li(item)


def ul(*items: str | n.ListBlock | n.ListItem) -> n.BulletList:
    return n.BulletList(content=_items(items))


def ol(*items: str | n.ListBlock | n.ListItem, start: int = 1) -> n.OrderedList:
    return n.OrderedList(content=_items(items), attrs=n.OrderAttrs(order=start))


def blockquote(*blocks: n.ListBlock) -> n.Blockquote:
    return n.Blockquote(content=list(blocks))


def panel(kind: n.PanelType, *blocks: n.PanelBlock) -> n.Panel:
    return n.Panel(attrs=n.PanelAttrs(panelType=kind), content=list(blocks))


def th(*blocks: str | n.CellBlock) -> n.TableHeader:
    return n.TableHeader(content=_blocks(blocks))


def tr(*cells: str | n.TableHeader | n.TableCell) -> n.TableRow:
    content = [_as_cell(cell) for cell in cells]
    return n.TableRow(content=content)


def _as_cell(cell: str | n.TableHeader | n.TableCell) -> n.TableHeader | n.TableCell:
    return td(cell) if isinstance(cell, str) else cell


def td(*blocks: str | n.CellBlock) -> n.TableCell:
    return n.TableCell(content=_blocks(blocks))


def _blocks[T: n.CellBlock](blocks: tuple[str | T, ...]) -> list[T | n.Paragraph]:
    return [_as_block(block) for block in blocks]


def _as_block[T: n.CellBlock](block: str | T) -> T | n.Paragraph:
    return p(block) if isinstance(block, str) else block


def table(*rows: n.TableRow) -> n.Table:
    return n.Table(content=list(rows))


def expand(title: str, *blocks: n.ExpandBlock) -> n.Expand:
    return n.Expand(attrs=n.ExpandAttrs(title=title), content=list(blocks))


def doc(*blocks: n.Block) -> n.Doc:
    return n.Doc(content=list(blocks))
