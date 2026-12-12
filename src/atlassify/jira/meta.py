import re
from collections.abc import AsyncIterator
from typing import Any

from ..adf import Doc
from ..core.client import API, segment
from ..core.errors import ValidationFailed
from ..core.pagination import OffsetPaginator, Page
from .cache import Cache
from .models import FieldMeta, IssueCreate, IssueType, IssueUpdate

_ISSUE = "/rest/api/3/issue"


class CreateMetaResource:
    def __init__(self, api: API) -> None:
        self._api = api

    def _pages[T: IssueType | FieldMeta](
        self, project: str, suffix: str, key: str, model: type[T]
    ) -> AsyncIterator[T]:
        path = f"{_ISSUE}/createmeta/{segment(project)}/issuetypes{suffix}"

        async def fetch(start: int) -> Page:
            return await self._api.page(path, params={"startAt": start, "maxResults": 50})

        return aiter(OffsetPaginator(fetch, model.model_validate, key))

    def issue_types(self, project: str) -> AsyncIterator[IssueType]:
        return self._pages(project, "", "issueTypes", IssueType)

    def fields(self, project: str, issue_type_id: str) -> AsyncIterator[FieldMeta]:
        return self._pages(project, f"/{segment(issue_type_id)}", "fields", FieldMeta)


def _system_fields(issue: IssueCreate | IssueUpdate) -> dict[str, Any]:
    updating = isinstance(issue, IssueUpdate)
    fields: dict[str, Any] = {}
    for key in ("summary", "description", "labels", "priority", "assignee_account_id", "parent"):
        if updating and key not in issue.model_fields_set:
            continue
        value = getattr(issue, key)
        if value is None and not updating:
            continue
        target = "assignee" if key == "assignee_account_id" else key
        if value is not None:
            if key == "description":
                value = value.model_dump()
            elif key == "assignee_account_id":
                value = {"accountId": value}
            elif key == "priority":
                value = {"name": value}
            elif key == "parent":
                value = {"key": value}
        fields[target] = value
    return fields


def is_custom_id(value: str) -> bool:
    return re.fullmatch(r"customfield_\d+", value) is not None


def _option(meta: FieldMeta, value: object) -> object:
    if isinstance(value, list):
        return [_option(meta, item) for item in value]
    allowed = meta.allowed_values
    if allowed is None or len(allowed) == 0:
        schema = meta.field_schema
        if (
            isinstance(value, str)
            and schema is not None
            and (schema.type == "option" or schema.items == "option")
        ):
            return {"value": value}
        return value
    if isinstance(value, dict):
        identifiers = {
            k: str(v) for k, v in value.items() if k in {"id", "name", "value", "key", "accountId"}
        }
    else:
        identifiers = {}
    for entry in allowed:
        if isinstance(entry, dict):
            if isinstance(value, dict):
                if identifiers and all(
                    k in entry and str(entry[k]) == v for k, v in identifiers.items()
                ):
                    return value
            elif any(
                k in entry and str(entry[k]) == str(value) for k in ("value", "name", "id", "key")
            ):
                for key in ("id", "value", "name", "key"):
                    if key in entry:
                        return {key: entry[key]}
        elif entry == value:
            return value
    raise ValueError(f"{value!r} is not allowed for {meta.name}")


class FieldResolver:
    def __init__(self, meta: CreateMetaResource, *, ttl: float = 300) -> None:
        self.meta = meta
        self._types = Cache[str, list[IssueType]](ttl)
        self._fields = Cache[tuple[str, str], list[FieldMeta]](ttl)

    def clear(self) -> None:
        self._types.clear()
        self._fields.clear()

    def invalid(self, errors: dict[str, str], *, issue_key: str | None = None) -> ValidationFailed:
        message = ", ".join(f"{key}: {value}" for key, value in errors.items())
        return ValidationFailed(
            message,
            method="POST" if issue_key is None else "PUT",
            url=self.meta._api.base_url
            + _ISSUE
            + ("" if issue_key is None else f"/{segment(issue_key)}"),
            body={"errors": errors, "errorMessages": [message]},
        )

    async def issue_type_id(self, project: str, name: str) -> str:
        if name.isdecimal():
            return name
        async with self._types.lock(project):
            types = self._types.get(project)
            if types is None:
                types = [t async for t in self.meta.issue_types(project)]
                self._types.put(project, types)
        matches = [t.id for t in types if t.name.casefold() == name.casefold()]
        if len(matches) != 1:
            raise self.invalid(
                {"issuetype": f"Unknown or ambiguous issue type {name!r} in {project}"}
            )
        return matches[0]

    async def metadata(self, project: str, issue_type: str) -> list[FieldMeta]:
        type_id = await self.issue_type_id(project, issue_type)
        key = (project, type_id)
        async with self._fields.lock(key):
            fields = self._fields.get(key)
            if fields is None:
                fields = [f async for f in self.meta.fields(project, type_id)]
                self._fields.put(key, fields)
            return fields

    def custom_id(self, fields: list[FieldMeta], name: str, *, issue_key: str | None = None) -> str:
        matches = [
            f.field_id
            for f in fields
            if is_custom_id(f.field_id)
            and (f.field_id == name if is_custom_id(name) else f.name.casefold() == name.casefold())
        ]
        if len(matches) != 1:
            raise self.invalid(
                {name: "Unknown or ambiguous custom field for this issue type"}, issue_key=issue_key
            )
        return matches[0]

    def _resolve(
        self,
        fields: dict[str, Any],
        issue: IssueCreate | IssueUpdate,
        metadata: list[FieldMeta],
        *,
        issue_key: str | None = None,
    ) -> dict[str, Any]:
        for name, value in issue.custom_fields.items():
            key = self.custom_id(metadata, name, issue_key=issue_key)
            if key in fields:
                raise self.invalid({name: f"Duplicate field {key}"}, issue_key=issue_key)
            fields[key] = value.model_dump() if isinstance(value, Doc) else value
        errors: dict[str, str] = {}
        for meta in metadata:
            key = meta.field_id
            value = fields.get(key)
            if value in (None, "", []):
                if isinstance(issue, IssueCreate) and meta.required and not meta.has_default_value:
                    errors[key] = f"{meta.name} is required"
            elif is_custom_id(key) or meta.allowed_values is not None:
                try:
                    fields[key] = _option(meta, value)
                except ValueError as exc:
                    errors[key] = str(exc)
        if errors:
            raise self.invalid(errors, issue_key=issue_key)
        return fields

    async def create_fields(self, issue: IssueCreate) -> dict[str, Any]:
        type_id = await self.issue_type_id(issue.project, issue.issue_type)
        metadata = await self.metadata(issue.project, type_id)
        fields = {
            "project": {"key": issue.project},
            "issuetype": {"id": type_id},
            **_system_fields(issue),
        }
        return self._resolve(fields, issue, metadata)

    def update_fields(
        self, issue_key: str, issue: IssueUpdate, metadata: list[FieldMeta] | None
    ) -> dict[str, Any]:
        fields = _system_fields(issue)
        if metadata is not None:
            return self._resolve(fields, issue, metadata, issue_key=issue_key)
        return {**fields, **issue.model_dump(include={"custom_fields"})["custom_fields"]}
