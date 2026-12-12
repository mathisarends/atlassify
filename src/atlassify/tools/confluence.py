import json
from typing import Any

from pydantic import Field

from ..adf import MediaSingle, from_markdown, image_sources, to_markdown
from ..confluence import Attachment, ConfluenceClient, PageUpdate
from ..core import Upload
from .spec import Output, Tool, ToolInput, UploadResolver, resolve_uploads, take


class ListSpaces(ToolInput):
    limit: int = Field(default=50, ge=1, le=200)


class SearchPages(ToolInput):
    query: str = Field(min_length=1, description="Words to look for in page titles and text.")
    space: str | None = Field(default=None, description="Restrict to a space key, e.g. DOCS.")
    limit: int = Field(default=10, ge=1, le=50)


class GetPage(ToolInput):
    page_id: str


class UpsertPage(ToolInput):
    space: str = Field(description="Space key, e.g. DOCS.")
    title: str = Field(min_length=1, description="A page with this exact title is replaced.")
    body: str = Field(
        description="Markdown. Write ![alt](name) to show an attached image or video."
    )
    parent_id: str | None = Field(default=None, description="ID of the page to nest under.")
    attachments: list[str] = Field(
        default_factory=list,
        description="Names of files to attach, e.g. screenshots or screen recordings.",
    )


def _quoted(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


class ConfluenceTools:
    """Confluence operations with flat, Markdown-based arguments for a language model."""

    def __init__(self, confluence: ConfluenceClient, uploads: UploadResolver | None = None) -> None:
        self._confluence = confluence
        self._uploads = uploads

    def tools(self) -> list[Tool[Any]]:
        return [
            Tool(
                "confluence_list_spaces",
                "List Confluence spaces.",
                ListSpaces,
                self.list_spaces,
                read_only=True,
            ),
            Tool(
                "confluence_search_pages",
                "Find Confluence pages by text.",
                SearchPages,
                self.search,
                read_only=True,
            ),
            Tool(
                "confluence_get_page",
                "Read a Confluence page as Markdown.",
                GetPage,
                self.get_page,
                read_only=True,
            ),
            Tool(
                "confluence_upsert_page",
                "Create a Confluence page, or replace the page with the same title in the space.",
                UpsertPage,
                self.upsert_page,
            ),
        ]

    async def list_spaces(self, args: ListSpaces) -> Output:
        spaces = await take(self._confluence.spaces.all(limit=args.limit), args.limit)
        return {"spaces": [{"key": s.key, "name": s.name, "id": s.id} for s in spaces]}

    async def search(self, args: SearchPages) -> Output:
        cql = f"type = page AND text ~ {_quoted(args.query)}"
        if args.space is not None:
            cql += f" AND space = {_quoted(args.space)}"
        pages = self._confluence.pages
        hits = await take(pages.search(cql, limit=args.limit), args.limit)
        return {
            "pages": [
                {
                    "id": hit.content.id if hit.content else None,
                    "title": hit.title,
                    "excerpt": hit.excerpt,
                    "url": pages.web_url(hit),
                }
                for hit in hits
            ]
        }

    async def get_page(self, args: GetPage) -> Output:
        pages = self._confluence.pages
        page = await pages.get(args.page_id, body=True)
        return {
            "id": page.id,
            "title": page.title,
            "version": page.version.number if page.version else None,
            "url": pages.web_url(page),
            "body": to_markdown(page.body),
        }

    async def upsert_page(self, args: UpsertPage) -> Output:
        uploads = await resolve_uploads(self._uploads, args.attachments)
        pages = self._confluence.pages
        page = await pages.upsert(
            args.space, args.title, from_markdown(args.body), parent_id=args.parent_id
        )
        if uploads:
            # Files attach to an existing page, so the body is written again to show them.
            attached = await self._confluence.attachments.upload(page.id, list(uploads.values()))
            media = self._media(page.id, uploads, attached, args.body)
            if media:
                shown = PageUpdate(
                    title=args.title,
                    body=from_markdown(args.body, media=media),
                    parent_id=args.parent_id,
                    version=page.version.number + 1 if page.version else None,
                )
                page = await pages.update(page.id, shown)
        return {
            "id": page.id,
            "title": page.title,
            "version": page.version.number if page.version else None,
            "url": pages.web_url(page),
            "attachments": [upload.filename for upload in uploads.values()],
        }

    def _media(
        self, page_id: str, uploads: dict[str, Upload], attached: list[Attachment], markdown: str
    ) -> dict[str, MediaSingle]:
        by_title = {attachment.title: attachment for attachment in attached}
        shown = set(image_sources(markdown))
        media: dict[str, MediaSingle] = {}
        for name, upload in uploads.items():
            sources = shown & {name, upload.filename}
            attachment = by_title.get(upload.filename)
            if attachment is None or attachment.file_id is None or not sources:
                continue
            node = self._confluence.attachments.media(page_id, attachment)
            media.update(dict.fromkeys(sources, node))
        return media
