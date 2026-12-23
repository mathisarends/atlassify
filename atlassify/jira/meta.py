import re
from collections.abc import AsyncIterator, Callable, Mapping
from datetime import date
from typing import Any

from pydantic import JsonValue, TypeAdapter

from atlassify.adf import Doc
from atlassify.core import (
    API,
    InvalidArgument,
    OffsetPaginator,
    Page,
    ValidationFailed,
    segment,
)

from .cache import Cache
from .models import FieldMeta, IssueCreate, IssueType, IssueUpdate

_ISSUE = "/rest/api/3/issue"
_OPTION_KEYS = ("id", "value", "name", "key")
_LISTED = 25
_JSON_ADAPTER = TypeAdapter[JsonValue](JsonValue)


class CreateMetaResource:
    def __init__(self, api: API) -> None:
        self._api = api

    def issue_url(self, issue_key: str | None) -> str:
        path = _ISSUE if issue_key is None else f"{_ISSUE}/{segment(issue_key)}"
        return self._api.base_url + path

    def _pages[T: IssueType | FieldMeta](
        self, project: str, model: type[T], *, suffix: str, key: str
    ) -> AsyncIterator[T]:
        path = f"{_ISSUE}/createmeta/{segment(project)}/issuetypes{suffix}"

        async def fetch(start: int) -> Page:
            return await self._api.page(
                path, params={"startAt": start, "maxResults": 50}
            )

        return aiter(OffsetPaginator(fetch, model.model_validate, key))

    def issue_types(self, project: str) -> AsyncIterator[IssueType]:
        return self._pages(project, IssueType, suffix="", key="issueTypes")

    def fields(self, project: str, issue_type_id: str) -> AsyncIterator[FieldMeta]:
        return self._pages(
            project, FieldMeta, suffix=f"/{segment(issue_type_id)}", key="fields"
        )


def _same(value: JsonValue) -> JsonValue:
    return value


def _document(value: Doc) -> JsonValue:
    return _JSON_ADAPTER.validate_python(value.model_dump(mode="json"))


def _named(value: str) -> JsonValue:
    return {"name": value}


def _all_named(values: list[str]) -> JsonValue:
    return [_named(value) for value in values]


def _account(value: str) -> JsonValue:
    return {"accountId": value}


def _issue(value: str) -> JsonValue:
    return {"key": value}


def _day(value: date) -> JsonValue:
    return value.isoformat()


_WIRE: dict[str, tuple[str, Callable[[Any], JsonValue]]] = {
    "summary": ("summary", _same),
    "description": ("description", _document),
    "labels": ("labels", _same),
    "priority": ("priority", _named),
    "assignee_account_id": ("assignee", _account),
    "parent": ("parent", _issue),
    "components": ("components", _all_named),
    "fix_versions": ("fixVersions", _all_named),
    "due_date": ("duedate", _day),
}


def _system_fields(issue: IssueCreate | IssueUpdate) -> dict[str, JsonValue]:
    updating = isinstance(issue, IssueUpdate)
    fields: dict[str, JsonValue] = {}
    for key, (target, wire) in _WIRE.items():
        value = getattr(issue, key)
        maybe_missing_on_create_screen = value in (None, [])
        omitted = (
            key not in issue.model_fields_set
            if updating
            else maybe_missing_on_create_screen
        )
        if omitted:
            continue
        fields[target] = wire(value) if value is not None else None
    return fields


def is_custom_id(value: str) -> bool:
    return re.fullmatch(r"customfield_\d+", value) is not None


def _option(meta: FieldMeta, value: JsonValue) -> JsonValue:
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
    for entry in allowed:
        if not isinstance(entry, dict):
            if entry == value:
                return value
            continue
        if isinstance(value, dict):
            if _matches_option(entry, value):
                return value
        elif any(k in entry and _same_text(entry[k], value) for k in _OPTION_KEYS):
            key = next(k for k in _OPTION_KEYS if k in entry)
            return {key: entry[key]}
    listed = ", ".join(meta.options[:_LISTED])
    raise InvalidArgument(
        f"{value!r} is not allowed for {meta.name}. Allowed: {listed}"
    )


def _same_text(left: object, right: object) -> bool:
    return str(left).casefold() == str(right).casefold()


def _matches_option(
    entry: Mapping[str, JsonValue], value: Mapping[str, JsonValue]
) -> bool:
    keys = value.keys() & {*_OPTION_KEYS, "accountId"}
    return bool(keys) and all(
        k in entry and str(entry[k]) == str(value[k]) for k in keys
    )


class FieldResolver:
    def __init__(self, meta: CreateMetaResource, *, ttl: float = 300) -> None:
        self.meta = meta
        self._types = Cache[str, list[IssueType]](ttl)
        self._fields = Cache[tuple[str, str], list[FieldMeta]](ttl)

    def clear(self) -> None:
        self._types.clear()
        self._fields.clear()

    async def create_fields(self, issue: IssueCreate) -> dict[str, JsonValue]:
        type_id = await self.issue_type_id(issue.project, issue.issue_type)
        metadata = await self.metadata(issue.project, type_id)
        fields: dict[str, JsonValue] = {
            "project": {"key": issue.project},
            "issuetype": {"id": type_id},
            **_system_fields(issue),
        }
        return self._resolve(fields, issue, metadata)

    async def metadata(self, project: str, issue_type: str) -> list[FieldMeta]:
        type_id = await self.issue_type_id(project, issue_type)
        key = (project, type_id)
        async with self._fields.lock(key):
            fields = self._fields.get(key)
            if fields is None:
                fields = [f async for f in self.meta.fields(project, type_id)]
                self._fields.put(key, fields)
            return fields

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

    def field_id(
        self, fields: list[FieldMeta], name: str, *, issue_key: str | None = None
    ) -> str:
        matches = [
            f.field_id
            for f in fields
            if name in (f.field_id, f.name) or _same_text(f.name, name)
        ]
        if len(matches) != 1:
            known = ", ".join(sorted(f.name for f in fields)[:_LISTED])
            message = f"Unknown or ambiguous field for this issue type. Fields: {known}"
            raise self.invalid({name: message}, issue_key=issue_key)
        return matches[0]

    def invalid(
        self, errors: dict[str, str], *, issue_key: str | None = None
    ) -> ValidationFailed:
        message = ", ".join(f"{key}: {value}" for key, value in errors.items())
        return ValidationFailed(
            message,
            method="POST" if issue_key is None else "PUT",
            url=self.meta.issue_url(issue_key),
            body={"errors": errors, "errorMessages": [message]},
        )

    def _resolve(
        self,
        fields: dict[str, JsonValue],
        issue: IssueCreate | IssueUpdate,
        metadata: list[FieldMeta],
        *,
        issue_key: str | None = None,
    ) -> dict[str, JsonValue]:
        for name, value in issue.custom_fields.items():
            key = self.field_id(metadata, name, issue_key=issue_key)
            if key in fields:
                raise self.invalid(
                    {name: f"Duplicate field {key}"}, issue_key=issue_key
                )
            fields[key] = _document(value) if isinstance(value, Doc) else value
        errors: dict[str, str] = {}
        for meta in metadata:
            key = meta.field_id
            value = fields.get(key)
            if value in (None, "", []):
                if (
                    isinstance(issue, IssueCreate)
                    and meta.required
                    and not meta.has_default_value
                ):
                    errors[key] = f"{meta.name} is required"
            elif is_custom_id(key) or meta.allowed_values is not None:
                try:
                    fields[key] = _option(meta, value)
                except InvalidArgument as exc:
                    errors[key] = exc.message
        if errors:
            raise self.invalid(errors, issue_key=issue_key)
        return fields

    def update_fields(
        self, issue_key: str, issue: IssueUpdate, metadata: list[FieldMeta] | None
    ) -> dict[str, JsonValue]:
        fields = _system_fields(issue)
        if metadata is not None:
            return self._resolve(fields, issue, metadata, issue_key=issue_key)
        for field_id, value in issue.custom_fields.items():
            fields[field_id] = _document(value) if isinstance(value, Doc) else value
        return fields
