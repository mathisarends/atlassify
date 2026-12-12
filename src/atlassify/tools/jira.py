from datetime import date
from typing import Any, TypedDict

from pydantic import Field

from ..adf import MediaSingle, from_markdown, image_sources, to_markdown
from ..core import AtlassianError, Upload
from ..jira import Dedupe, FieldMeta, Issue, IssueCreate, IssueUpdate, JiraClient
from .spec import NoInput, Output, Tool, ToolInput, UploadResolver, resolve_uploads, take

_MARKDOWN = "Markdown. Write ![alt](name) to show an attached image or video at that spot."
_FILES = "Names of files to attach, e.g. screenshots or screen recordings."
_FIXED = frozenset({"project", "issuetype"})


class ListProjects(ToolInput):
    query: str | None = Field(default=None, description="Filter by project key or name.")
    limit: int = Field(default=50, ge=1, le=200)


class ProjectInput(ToolInput):
    project: str = Field(description="Project key, e.g. SHOP.")


class DescribeFields(ProjectInput):
    issue_type: str = Field(description="Issue type name or ID, e.g. Bug.")


class SearchIssues(ToolInput):
    jql: str = Field(description="JQL, e.g. project = SHOP AND status != Done ORDER BY created.")
    limit: int = Field(default=20, ge=1, le=100)


class GetIssue(ToolInput):
    key: str = Field(description="Issue key, e.g. SHOP-12.")
    comments: int = Field(default=5, ge=0, le=50, description="Latest comments to include.")


class CreateIssue(ProjectInput):
    issue_type: str = Field(description="Issue type name or ID, e.g. Bug.")
    summary: str = Field(min_length=1)
    description: str | None = Field(default=None, description=_MARKDOWN)
    labels: list[str] = Field(default_factory=list)
    priority: str | None = None
    assignee_account_id: str | None = Field(
        default=None, description="Account ID from jira_find_users."
    )
    parent: str | None = Field(default=None, description="Key of the parent issue or epic.")
    components: list[str] = Field(default_factory=list)
    fix_versions: list[str] = Field(default_factory=list)
    due_date: date | None = None
    fields: dict[str, Any] = Field(
        default_factory=dict,
        description="Other fields by display name or ID, as listed by jira_describe_fields.",
    )
    attachments: list[str] = Field(default_factory=list, description=_FILES)
    dedupe_key: str | None = Field(
        default=None,
        min_length=1,
        description="Stable identifier of the reported problem. An open issue created earlier "
        "with the same key is returned instead of a duplicate.",
    )


class UpdateIssue(ToolInput):
    """Only the arguments that are passed change. Null clears a field."""

    key: str = Field(description="Issue key, e.g. SHOP-12.")
    summary: str | None = None
    description: str | None = Field(default=None, description="Markdown. Replaces the text.")
    labels: list[str] | None = Field(default=None, description="Replaces all labels.")
    priority: str | None = None
    assignee_account_id: str | None = None
    parent: str | None = None
    components: list[str] | None = None
    fix_versions: list[str] | None = None
    due_date: date | None = None
    fields: dict[str, Any] = Field(
        default_factory=dict, description="Other fields by display name or ID."
    )


class AddComment(ToolInput):
    key: str = Field(description="Issue key, e.g. SHOP-12.")
    body: str = Field(min_length=1, description=_MARKDOWN)
    attachments: list[str] = Field(default_factory=list, description=_FILES)


class AttachFiles(ToolInput):
    key: str = Field(description="Issue key, e.g. SHOP-12.")
    attachments: list[str] = Field(min_length=1, description=_FILES)


class TransitionIssue(ToolInput):
    key: str = Field(description="Issue key, e.g. SHOP-12.")
    to: str = Field(description="Target status or transition name, e.g. In Progress.")


class LinkIssues(ToolInput):
    outward_key: str = Field(description="The issue that acts, e.g. the one that blocks.")
    inward_key: str = Field(description="The issue acted upon, e.g. the one that is blocked.")
    link_type: str = Field(default="Relates", description="Link type name, e.g. Blocks.")


class FindUsers(ProjectInput):
    query: str = Field(description="Part of a name or email address.")
    limit: int = Field(default=10, ge=1, le=50)


class IssueBrief(TypedDict):
    key: str
    url: str | None
    summary: str | None
    status: str | None
    type: str | None
    assignee: str | None


def _field(meta: FieldMeta) -> dict[str, Any]:
    schema = meta.field_schema
    described: dict[str, Any] = {
        "id": meta.field_id,
        "name": meta.name,
        "required": meta.required and not meta.has_default_value,
        "type": schema.items or schema.type if schema is not None else None,
    }
    if meta.options:
        described["allowed_values"] = meta.options[:50]
    return described


class JiraTools:
    """Jira operations with flat, Markdown-based arguments for a language model."""

    def __init__(self, jira: JiraClient, uploads: UploadResolver | None = None) -> None:
        self._jira = jira
        self._uploads = uploads

    def tools(self) -> list[Tool[Any]]:
        return [
            Tool(
                "jira_whoami",
                "Show the Jira account this connection acts as. Use it to check the connection.",
                NoInput,
                self.whoami,
                read_only=True,
            ),
            Tool(
                "jira_list_projects",
                "List Jira projects.",
                ListProjects,
                self.list_projects,
                read_only=True,
            ),
            Tool(
                "jira_list_issue_types",
                "List the issue types a project offers.",
                ProjectInput,
                self.list_issue_types,
                read_only=True,
            ),
            Tool(
                "jira_describe_fields",
                "List the fields of an issue type with required flags and allowed values. "
                "Call it before creating an issue in an unfamiliar project.",
                DescribeFields,
                self.describe_fields,
                read_only=True,
            ),
            Tool(
                "jira_search_issues",
                "Search issues with JQL.",
                SearchIssues,
                self.search,
                read_only=True,
            ),
            Tool(
                "jira_get_issue",
                "Read an issue with its description, attachments and latest comments.",
                GetIssue,
                self.get_issue,
                read_only=True,
            ),
            Tool(
                "jira_find_users",
                "Find people who can be assigned in a project.",
                FindUsers,
                self.find_users,
                read_only=True,
            ),
            Tool("jira_create_issue", "Create an issue.", CreateIssue, self.create_issue),
            Tool("jira_update_issue", "Change fields of an issue.", UpdateIssue, self.update_issue),
            Tool("jira_add_comment", "Comment on an issue.", AddComment, self.add_comment),
            Tool("jira_attach_files", "Attach files to an issue.", AttachFiles, self.attach_files),
            Tool(
                "jira_transition_issue",
                "Move an issue to another status.",
                TransitionIssue,
                self.transition,
            ),
            Tool(
                "jira_link_issues",
                'Link two issues, read as "outward_key <link type> inward_key".',
                LinkIssues,
                self.link,
            ),
        ]

    async def whoami(self, args: NoInput) -> Output:
        user = await self._jira.users.myself()
        return {"account_id": user.account_id, "display_name": user.display_name}

    async def list_projects(self, args: ListProjects) -> Output:
        projects = await take(self._jira.projects.search(args.query), args.limit)
        return {"projects": [{"key": p.key, "name": p.name} for p in projects]}

    async def list_issue_types(self, args: ProjectInput) -> Output:
        types = [t async for t in self._jira.meta.issue_types(args.project)]
        return {"issue_types": [{"id": t.id, "name": t.name, "subtask": t.subtask} for t in types]}

    async def describe_fields(self, args: DescribeFields) -> Output:
        fields = await self._jira.issues.resolver.metadata(args.project, args.issue_type)
        return {"fields": [_field(f) for f in fields if f.field_id not in _FIXED]}

    async def search(self, args: SearchIssues) -> Output:
        found = self._jira.issues.search(
            args.jql, fields=("summary", "status", "issuetype", "assignee"), max_results=args.limit
        )
        return {"issues": [self._brief(issue) for issue in await take(found, args.limit)]}

    async def get_issue(self, args: GetIssue) -> Output:
        issue = await self._jira.issues.get(args.key)
        latest = self._jira.issues.comments(args.key, newest_first=True)
        comments = [
            {
                "author": c.author.display_name if c.author else None,
                "created": c.created,
                "body": to_markdown(c.body),
            }
            for c in reversed(await take(latest, args.comments))
        ]
        fields = issue.fields
        return {
            **self._brief(issue),
            "priority": fields.priority.name if fields.priority else None,
            "labels": fields.labels,
            "parent": fields.parent.key if fields.parent else None,
            "description": to_markdown(fields.description),
            "attachments": [a.filename for a in fields.attachments],
            "comments": comments,
        }

    async def find_users(self, args: FindUsers) -> Output:
        users = await self._jira.users.assignable(args.project, args.query, limit=args.limit)
        return {
            "users": [
                {"account_id": u.account_id, "display_name": u.display_name}
                for u in users
                if u.active
            ]
        }

    async def create_issue(self, args: CreateIssue) -> Output:
        uploads = await resolve_uploads(self._uploads, args.attachments)
        text = args.description or ""
        issue = IssueCreate(
            description=from_markdown(text) if text else None,
            custom_fields=args.fields,
            **args.model_dump(exclude={"description", "fields", "attachments", "dedupe_key"}),
        )
        created = True
        if args.dedupe_key is not None:
            result = await self._jira.issues.ensure(issue, dedupe=Dedupe(key=args.dedupe_key))
            ref, created = result.issue, result.created
        else:
            ref = await self._jira.issues.create(issue)
        outcome: dict[str, Any] = {
            "key": ref.key,
            "url": self._jira.issues.web_url(ref.key),
            "created": created,
        }
        if not created or not uploads:
            return outcome
        # The issue exists now. Report a failed upload instead of inviting a duplicate.
        try:
            media = await self._attach(ref.key, uploads, text)
            if media:
                shown = IssueUpdate(description=from_markdown(text, media=media))
                await self._jira.issues.update(ref.key, shown)
        except AtlassianError as exc:
            return {**outcome, "attachment_error": exc.message}
        return {**outcome, "attachments": [upload.filename for upload in uploads.values()]}

    def _brief(self, issue: Issue) -> IssueBrief:
        fields = issue.fields
        return IssueBrief(
            key=issue.key,
            url=self._jira.issues.web_url(issue.key),
            summary=fields.summary,
            status=fields.status.name if fields.status else None,
            type=fields.issue_type.name if fields.issue_type else None,
            assignee=fields.assignee.display_name if fields.assignee else None,
        )

    async def _attach(
        self, key: str, uploads: dict[str, Upload], markdown: str
    ) -> dict[str, MediaSingle]:
        """Upload files and return media nodes for the ones the Markdown shows inline."""
        attached = await self._jira.attachments.upload(key, list(uploads.values()))
        by_name = {attachment.filename: attachment for attachment in attached}
        shown = set(image_sources(markdown))
        media: dict[str, MediaSingle] = {}
        for name, upload in uploads.items():
            sources = shown & {name, upload.filename}
            attachment = by_name.get(upload.filename)
            if attachment is None or not sources:
                continue
            try:
                node = await self._jira.attachments.media(attachment)
            except AtlassianError:
                # The media lookup is undocumented. The file stays attached either way.
                continue
            media.update(dict.fromkeys(sources, node))
        return media

    async def update_issue(self, args: UpdateIssue) -> Output:
        changes = args.model_dump(exclude_unset=True, exclude={"key", "fields"})
        if changes.get("description") is not None:
            changes["description"] = from_markdown(changes["description"])
        if not changes and not args.fields:
            raise ValueError("Pass at least one field to change")
        update = IssueUpdate.model_validate({**changes, "custom_fields": args.fields})
        await self._jira.issues.update(args.key, update)
        return {"key": args.key, "url": self._jira.issues.web_url(args.key), "updated": True}

    async def add_comment(self, args: AddComment) -> Output:
        uploads = await resolve_uploads(self._uploads, args.attachments)
        media = await self._attach(args.key, uploads, args.body) if uploads else {}
        body = from_markdown(args.body, media=media)
        comment = await self._jira.issues.add_comment(args.key, body)
        return {
            "key": args.key,
            "comment_id": comment.id,
            "url": self._jira.issues.web_url(args.key),
            "attachments": [upload.filename for upload in uploads.values()],
        }

    async def attach_files(self, args: AttachFiles) -> Output:
        uploads = await resolve_uploads(self._uploads, args.attachments)
        attached = await self._jira.attachments.upload(args.key, list(uploads.values()))
        return {"key": args.key, "attachments": [a.filename for a in attached]}

    async def transition(self, args: TransitionIssue) -> Output:
        taken = await self._jira.issues.transition(args.key, args.to)
        return {"key": args.key, "status": taken.status}

    async def link(self, args: LinkIssues) -> Output:
        await self._jira.issues.link(args.outward_key, args.inward_key, args.link_type)
        return {"linked": [args.outward_key, args.inward_key], "link_type": args.link_type}
