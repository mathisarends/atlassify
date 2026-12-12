from collections.abc import AsyncIterator, Sequence
from json import dumps

from ..adf import Doc, doc, p
from ..core.client import API, segment
from ..core.pagination import Page, TokenPaginator
from .cache import Cache
from .dedupe import Dedupe
from .meta import FieldResolver, is_custom_id
from .models import Comment, CreateResult, Issue, IssueCreate, IssueRef, IssueUpdate, RemoteLink

_ISSUE = "/rest/api/3/issue"


def _fields_param(fields: Sequence[str]) -> str:
    return fields if isinstance(fields, str) else ",".join(fields)


class IssuesResource:
    def __init__(self, api: API, resolver: FieldResolver, *, dedupe_ttl: float = 30) -> None:
        self._api = api
        self.resolver = resolver
        self._recent = Cache[str, IssueRef](dedupe_ttl)

    async def create(self, issue: IssueCreate, *, idempotent: bool = False) -> IssueRef:
        fields = await self.resolver.create_fields(issue)
        response = await self._api.request(
            "POST", _ISSUE, json={"fields": fields}, idempotent=idempotent
        )
        return IssueRef.model_validate(response.json())

    async def get(self, key: str, *, fields: Sequence[str] | None = None) -> Issue:
        params = {"fields": _fields_param(fields)} if fields is not None else None
        response = await self._api.request("GET", f"{_ISSUE}/{segment(key)}", params=params)
        return Issue.model_validate(response.json())

    async def update(self, key: str, issue: IssueUpdate) -> None:
        metadata = None
        if any(not is_custom_id(name) for name in issue.custom_fields):
            current = (await self.get(key, fields=["project", "issuetype"])).fields
            if current.project is None or current.issue_type is None:
                raise self.resolver.invalid(
                    {"issuetype": "Missing project or issue type on issue"}, issue_key=key
                )
            metadata = await self.resolver.metadata(current.project.key, current.issue_type.id)
        fields = self.resolver.update_fields(key, issue, metadata)
        await self._api.request("PUT", f"{_ISSUE}/{segment(key)}", json={"fields": fields})

    def search(
        self,
        jql: str,
        *,
        fields: Sequence[str] = ("summary", "status", "labels"),
        max_results: int = 50,
    ) -> AsyncIterator[Issue]:
        async def fetch(token: str | None) -> Page:
            params: dict[str, str | int] = {
                "jql": jql,
                "fields": _fields_param(fields),
                "maxResults": max_results,
            }
            if token is not None:
                params["nextPageToken"] = token
            return await self._api.page("/rest/api/3/search/jql", params=params)

        return aiter(TokenPaginator(fetch, Issue.model_validate))

    async def add_remote_link(
        self, key: str, url: str, title: str, *, idempotent: bool = False
    ) -> RemoteLink:
        response = await self._api.request(
            "POST",
            f"{_ISSUE}/{segment(key)}/remotelink",
            json={"object": {"url": url, "title": title}},
            idempotent=idempotent,
        )
        return RemoteLink.model_validate(response.json())

    async def add_comment(self, key: str, body: Doc, *, idempotent: bool = False) -> Comment:
        response = await self._api.request(
            "POST",
            f"{_ISSUE}/{segment(key)}/comment",
            json={"body": body.model_dump()},
            idempotent=idempotent,
        )
        return Comment.model_validate(response.json())

    async def ensure(self, issue: IssueCreate, *, dedupe: Dedupe) -> CreateResult:
        fp = dedupe.fingerprint
        plan = await dedupe.strategy.prepare(issue, fp, self.resolver)
        query = f"project = {dumps(issue.project)} AND {plan.predicate} AND statusCategory != Done"
        async with self._recent.lock(query):
            match = self._recent.get(query)
            if match is None:
                fields = [plan.verify_field] if plan.verify_field is not None else ["labels"]
                async for candidate in self.search(query, fields=fields):
                    if (
                        plan.verify_field is None
                        or candidate.fields.raw.get(plan.verify_field) == fp
                    ):
                        match = candidate
                        break
            if match is None:
                created = await self.create(plan.issue)
                self._recent.put(query, created)
                return CreateResult(issue=created, created=True)
            if dedupe.on_duplicate == "comment":
                await self.add_comment(match.key, issue.description or doc(p(issue.summary)))
            return CreateResult(issue=match, created=False)
