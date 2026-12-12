from ..adf import MediaSingle, media
from ..core import API, Files, segment
from .models import Attachment


class AttachmentsResource:
    def __init__(self, api: API) -> None:
        self._api = api

    async def upload(self, page_id: str, files: Files) -> list[Attachment]:
        """Attach files to a page. A file with an existing name becomes its next version."""
        path = f"/wiki/rest/api/content/{segment(page_id)}/child/attachment"
        response = await self._api.request(
            "PUT", path, files=files, token="nocheck", data={"minorEdit": "true"}
        )
        return [Attachment.model_validate(item) for item in response.json()["results"]]

    def media(self, page_id: str, attachment: Attachment, *, alt: str | None = None) -> MediaSingle:
        """Return the node that shows an uploaded image or video inside this page's body."""
        if attachment.file_id is None:
            raise ValueError(f"Attachment {attachment.id} has no media file ID")
        return media(
            attachment.file_id,
            collection=f"contentId-{page_id}",
            alt=alt if alt is not None else attachment.title,
        )
