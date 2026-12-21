# Confluence and documents

`ConfluenceClient` works on its own as an async context manager, or as
`atl.confluence` on the `Atlassian` facade.

## Pages

- `confluence.spaces.get_by_key("DOCS")` resolves a space and
  `confluence.spaces.all()` iterates over the visible ones.
- `pages.upsert(space, title, body, parent_id=...)` accepts a space, a numeric
  space ID or a key. An exact current title match in that space gets updated.
  `pages.find(space, title)` performs the same lookup on its own.
- `pages.search('type = page AND text ~ "checkout"')` runs CQL through the
  [v1 search endpoint](https://developer.atlassian.com/cloud/confluence/rest/v1/api-group-search/).
  `pages.web_url(page_or_hit)` returns the browser link.
- `pages.create(PageCreate(space_id="7", title="Report", body=body))` creates
  a page. `pages.get(page_id, body=True)` requests ADF content.
- `pages.update(page_id, PageUpdate(title="Report", body=body))` fetches the
  current version and increments it. Supply the **next** version explicitly
  to skip the read. A concurrent edit can raise `Conflict`. Fetch the latest
  version before reconciling changes.
- `pages.children(page_id)` follows cursor links lazily. Atlassian marks the
  [child pages endpoint](https://developer.atlassian.com/cloud/confluence/rest/v2/api-group-children/#api-pages-id-children-get)
  deprecated.

## Attachments

`confluence.attachments.upload(page_id, files)` uses the
[v1 create or update attachment endpoint](https://developer.atlassian.com/cloud/confluence/rest/v1/api-group-content---attachments/)
alongside the [v2 page API](https://developer.atlassian.com/cloud/confluence/rest/v2/api-group-page/).
A file whose name already exists on the page becomes its next version.
Confluence returns the media file ID with the upload, so
`confluence.attachments.media(page_id, attachment)` needs no request.

## Documents

The builder in `atlassify.adf` includes `doc`, `p`, `h`, `ul`, `ol`, `li`,
`blockquote`, `panel`, `rule`, `code_block`, `expand` and tables built with
`table(tr(th("Name")), tr(td("Value")))`. Inline nodes include `text`,
`hard_break`, `mention`, `status` and `inline_card`. Use `b`, `em`, `code`,
`strike`, `underline` and `link` for marks.

See `atlassify.adf.nodes` for the typed models. Each `type` is a `StrEnum` member such as
`NodeType.PARAGRAPH` that compares equal to its wire string.

Pass the same `Doc` to both clients. Incoming documents with unsupported nodes
remain available as dictionaries. Request models reject extra fields. Every
response exposes its original `raw` mapping.

`adf.from_markdown(text)` converts CommonMark with tables and strikethrough.
Constructs a container cannot hold in ADF, such as a heading inside a list
item, become plain paragraphs.

An image turns into its own block: pass
`media={"cart.png": figure}` to place uploaded files by their Markdown target,
while http(s) targets become external images. `adf.image_sources(text)` lists
the targets, so you know which files to upload first.

`adf.to_markdown(doc)` renders any ADF document, including nodes without a model here such as task
lists, dates and emoji.
