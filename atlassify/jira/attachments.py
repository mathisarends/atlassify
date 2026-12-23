import re

from atlassify.adf import MediaSingle, media
from atlassify.core import API, AtlassianError, Files, segment

from .models import Attachment, AttachmentSettings

_MEDIA_ID = re.compile(r"/file/([0-9a-fA-F-]{36})(?:[/?]|$)")


class AttachmentsResource:
    def __init__(self, api: API) -> None:
        self._api = api

    async def upload(
        self, key: str, files: Files, *, idempotent: bool = False
    ) -> list[Attachment]:
        response = await self._api.request(
            "POST",
            f"/rest/api/3/issue/{segment(key)}/attachments",
            files=files,
            idempotent=idempotent,
        )
        return [Attachment.model_validate(item) for item in response.json()]

    async def settings(self) -> AttachmentSettings:
        response = await self._api.request("GET", "/rest/api/3/attachment/meta")
        return AttachmentSettings.model_validate(response.json())

    async def media(
        self, attachment: Attachment | str, *, alt: str | None = None
    ) -> MediaSingle:
        attachment_id = attachment if isinstance(attachment, str) else attachment.id
        path = f"/rest/api/3/attachment/content/{segment(attachment_id)}"
        response = await self._api.request("GET", path, redirect=True)
        match = _MEDIA_ID.search(response.headers.get("Location", ""))
        if match is None:
            raise AtlassianError(
                "Jira did not reveal the media file for this attachment",
                status=response.status_code,
                method="GET",
                url=self._api.base_url + path,
            )
        if alt is None and isinstance(attachment, Attachment):
            alt = attachment.filename
        return media(match.group(1), alt=alt)
