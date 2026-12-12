from ..core.client import API, Files, segment
from .models import Attachment


class AttachmentsResource:
    def __init__(self, api: API) -> None:
        self._api = api

    async def upload(self, key: str, files: Files, *, idempotent: bool = False) -> list[Attachment]:
        response = await self._api.request(
            "POST",
            f"/rest/api/3/issue/{segment(key)}/attachments",
            files=files,
            idempotent=idempotent,
        )
        return [Attachment.model_validate(item) for item in response.json()]
