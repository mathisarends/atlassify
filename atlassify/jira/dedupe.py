from dataclasses import dataclass
from hashlib import sha256
from typing import Literal, Protocol, override

from atlassify.core import InvalidArgument

from .meta import FieldResolver, is_custom_id
from .models import IssueCreate


@dataclass(frozen=True, slots=True)
class Fingerprint:
    predicate: str
    issue: IssueCreate
    verify_field: str | None = None


class DedupeStrategy(Protocol):
    async def prepare(
        self, issue: IssueCreate, fingerprint: str, resolver: FieldResolver
    ) -> Fingerprint:
        """Build a search predicate and creation payload without mutating issue."""
        ...


@dataclass(frozen=True, slots=True)
class LabelFingerprint(DedupeStrategy):
    @override
    async def prepare(
        self, issue: IssueCreate, fingerprint: str, resolver: FieldResolver
    ) -> Fingerprint:
        labels = list(dict.fromkeys([*issue.labels, fingerprint]))
        return Fingerprint(
            f'labels = "{fingerprint}"', issue.model_copy(update={"labels": labels})
        )


@dataclass(frozen=True, slots=True)
class CustomFieldFingerprint(DedupeStrategy):
    field: str

    @override
    async def prepare(
        self, issue: IssueCreate, fingerprint: str, resolver: FieldResolver
    ) -> Fingerprint:
        key = self.field
        if not is_custom_id(key):
            metadata = await resolver.metadata(issue.project, issue.issue_type)
            key = resolver.field_id(metadata, key)
        custom = {**issue.custom_fields, key: fingerprint}
        phrase_search = (
            f'cf[{key.removeprefix("customfield_")}] ~ "\\"{fingerprint}\\""'
        )
        return Fingerprint(
            phrase_search,
            issue.model_copy(update={"custom_fields": custom}),
            verify_field=key,
        )


@dataclass(frozen=True, slots=True)
class Dedupe:
    key: str
    on_duplicate: Literal["skip", "comment"] = "skip"
    strategy: DedupeStrategy = LabelFingerprint()

    def __post_init__(self) -> None:
        if not self.key or self.on_duplicate not in ("skip", "comment"):
            raise InvalidArgument("Provide a stable key and choose skip or comment")

    @property
    def fingerprint(self) -> str:
        return "fp-" + sha256(self.key.encode()).hexdigest()[:12]
