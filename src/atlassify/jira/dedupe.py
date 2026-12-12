from dataclasses import dataclass
from hashlib import sha256
from typing import Literal, Protocol

from .meta import FieldResolver, is_custom_id
from .models import IssueCreate


@dataclass(frozen=True, slots=True)
class Fingerprint:
    """The search predicate and the corresponding issue to create on a miss."""

    predicate: str
    issue: IssueCreate
    verify_field: str | None = None


class DedupeStrategy(Protocol):
    async def prepare(
        self, issue: IssueCreate, fingerprint: str, resolver: FieldResolver
    ) -> Fingerprint:
        """Build a search predicate and the matching creation payload without mutating issue."""
        ...


@dataclass(frozen=True, slots=True)
class LabelFingerprint:
    async def prepare(
        self, issue: IssueCreate, fingerprint: str, resolver: FieldResolver
    ) -> Fingerprint:
        labels = list(dict.fromkeys([*issue.labels, fingerprint]))
        return Fingerprint(f'labels = "{fingerprint}"', issue.model_copy(update={"labels": labels}))


@dataclass(frozen=True, slots=True)
class CustomFieldFingerprint:
    field: str

    async def prepare(
        self, issue: IssueCreate, fingerprint: str, resolver: FieldResolver
    ) -> Fingerprint:
        key = self.field
        if not is_custom_id(key):
            metadata = await resolver.metadata(issue.project, issue.issue_type)
            key = resolver.custom_id(metadata, key)
        custom = {**issue.custom_fields, key: fingerprint}
        # Text fields use JQL phrase search. Verify the raw value on every hit.
        predicate = f'cf[{key.removeprefix("customfield_")}] ~ "\\"{fingerprint}\\""'
        return Fingerprint(predicate, issue.model_copy(update={"custom_fields": custom}), key)


@dataclass(frozen=True, slots=True)
class Dedupe:
    key: str
    on_duplicate: Literal["skip", "comment"] = "skip"
    strategy: DedupeStrategy = LabelFingerprint()

    def __post_init__(self) -> None:
        if not self.key or self.on_duplicate not in ("skip", "comment"):
            raise ValueError("Provide a stable key and choose skip or comment")

    @property
    def fingerprint(self) -> str:
        return "fp-" + sha256(self.key.encode()).hexdigest()[:12]
