import httpx2

from atlassify.core import API, AuthStrategy, Client, RetryPolicy, Transport

from .attachments import AttachmentsResource
from .issues import IssuesResource
from .meta import CreateMetaResource, FieldResolver
from .projects import ProjectsResource
from .users import UsersResource


class JiraClient(Client):
    def __init__(
        self,
        *,
        auth: AuthStrategy,
        site: str | None = None,
        transport: Transport | None = None,
        http_client: httpx2.AsyncClient | None = None,
        retry: RetryPolicy = RetryPolicy(),
        metadata_ttl: float = 300,
        dedupe_ttl: float = 30,
    ) -> None:
        super().__init__(
            site=site,
            auth=auth,
            transport=transport,
            http_client=http_client,
            retry=retry,
        )
        api = API(self, "jira")
        self.meta = CreateMetaResource(api)
        self.issues = IssuesResource(
            api, FieldResolver(self.meta, ttl=metadata_ttl), dedupe_ttl=dedupe_ttl
        )
        self.attachments = AttachmentsResource(api)
        self.projects = ProjectsResource(api)
        self.users = UsersResource(api)
