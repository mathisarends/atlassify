import httpx2

from ..core.auth import AuthStrategy
from ..core.client import API, Client
from ..core.retry import RetryPolicy
from ..core.transport import Transport
from .attachments import AttachmentsResource
from .pages import PagesResource
from .spaces import SpacesResource


class ConfluenceClient(Client):
    def __init__(
        self,
        *,
        auth: AuthStrategy,
        site: str | None = None,
        transport: Transport | None = None,
        http_client: httpx2.AsyncClient | None = None,
        retry: RetryPolicy = RetryPolicy(),
    ) -> None:
        super().__init__(
            site=site, auth=auth, transport=transport, http_client=http_client, retry=retry
        )
        api = API(self, "confluence")
        self.spaces = SpacesResource(api)
        self.pages = PagesResource(api, self.spaces)
        self.attachments = AttachmentsResource(api)
