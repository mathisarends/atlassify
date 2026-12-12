from ..core.client import API, Files, segment
from .models import Attachment


class AttachmentsResource:
    def __init__(self, api: API) -> None:
        self._api = api

    async def upload(
        self, page_id: str, files: Files, *, idempotent: bool = False
    ) -> list[Attachment]:
        path = f"/wiki/rest/api/content/{segment(page_id)}/child/attachment"
        response = await self._api.request(
            "POST",
            path,
            files=files,
            token="nocheck",
            data={"minorEdit": "false"},
            idempotent=idempotent,
        )
        return [Attachment.model_validate(item) for item in response.json()["results"]]
