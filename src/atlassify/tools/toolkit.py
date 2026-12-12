from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from ..confluence import ConfluenceClient
from ..core import (
    AtlassianError,
    AuthenticationFailed,
    Conflict,
    InsufficientScope,
    NotFound,
    PermissionDenied,
    RateLimited,
    ReauthorizationRequired,
    ValidationFailed,
)
from ..jira import JiraClient
from .confluence import ConfluenceTools
from .jira import JiraTools
from .spec import Tool, ToolResult, UploadResolver


@dataclass(frozen=True, slots=True)
class _Failure:
    kind: str
    hint: str


# Ordered from the most specific error to the most general.
_FAILURES: dict[type[Exception], _Failure] = {
    ReauthorizationRequired: _Failure(
        "reauthorization_required",
        "A user must reconnect Atlassian for this workspace. Do not retry.",
    ),
    InsufficientScope: _Failure(
        "insufficient_scope",
        "The connection was not granted the scope for this operation. Do not retry.",
    ),
    AuthenticationFailed: _Failure(
        "authentication_failed", "Atlassian rejected the credentials. Do not retry."
    ),
    PermissionDenied: _Failure(
        "permission_denied", "The connected account may not do this in Atlassian."
    ),
    NotFound: _Failure(
        "not_found", "Check the key or ID. The item may be hidden from the connected account."
    ),
    ValidationFailed: _Failure(
        "validation_failed", "Correct the listed fields and call the tool again."
    ),
    Conflict: _Failure("conflict", "The item changed meanwhile. Read it again before retrying."),
    RateLimited: _Failure("rate_limited", "Wait before calling Atlassian again."),
    AtlassianError: _Failure("atlassian_error", "Atlassian could not complete the request."),
    ValidationError: _Failure("invalid_arguments", "Match the tool's input schema."),
    ValueError: _Failure("invalid_arguments", "Correct the arguments and call the tool again."),
    OSError: _Failure("file_error", "A file to attach could not be read."),
}


def _failed(error: Exception) -> ToolResult:
    failure = next(f for kind, f in _FAILURES.items() if isinstance(error, kind))
    data: dict[str, Any] = {
        "error": failure.kind,
        "message": _message(error),
        "hint": failure.hint,
    }
    if isinstance(error, ValidationFailed) and error.field_errors:
        data["field_errors"] = error.field_errors
    if isinstance(error, RateLimited) and error.retry_after is not None:
        data["retry_after_seconds"] = error.retry_after
    return ToolResult(data, error)


def _message(error: Exception) -> str:
    if isinstance(error, AtlassianError):
        return error.message
    if isinstance(error, ValidationError):
        problems = error.errors(include_url=False, include_input=False)
        return "; ".join(f"{'.'.join(map(str, p['loc']))}: {p['msg']}" for p in problems)
    return str(error)


def _product_tools(
    jira: JiraClient | None, confluence: ConfluenceClient | None, uploads: UploadResolver | None
) -> list[Tool[Any]]:
    tools: list[Tool[Any]] = []
    if jira is not None:
        tools += JiraTools(jira, uploads).tools()
    if confluence is not None:
        tools += ConfluenceTools(confluence, uploads).tools()
    return tools


class Toolkit:
    """The tools for one tenant's site, ready to register with an agent or an MCP server.

    Pass only the products the tenant connected. Attachment arguments need an upload
    resolver, which decides what files a model may send to the site.
    """

    def __init__(
        self,
        *,
        jira: JiraClient | None = None,
        confluence: ConfluenceClient | None = None,
        uploads: UploadResolver | None = None,
        read_only: bool = False,
    ) -> None:
        tools = _product_tools(jira, confluence, uploads)
        self.tools = tuple(tool for tool in tools if tool.read_only or not read_only)
        self._by_name = {tool.name: tool for tool in self.tools}

    async def call(self, name: str, arguments: Mapping[str, Any] | None = None) -> ToolResult:
        """Run a tool. Failures come back as data a model can act on, never as an exception."""
        tool = self._by_name.get(name)
        if tool is None:
            known = ", ".join(self._by_name)
            return _failed(ValueError(f"Unknown tool {name!r}. Available: {known}"))
        try:
            args = tool.input.model_validate(arguments if arguments is not None else {})
            output = await tool.run(args)
        except (AtlassianError, ValueError, OSError) as exc:
            return _failed(exc)
        return ToolResult(output)
