from typing import Any

import httpx2 as http
import pytest

from atlassify import (
    Atlassian,
    AtlassianError,
    InsufficientScope,
    NotFound,
    PermissionDenied,
    RateLimited,
    ServerError,
    ValidationFailed,
)
from atlassify.tools import Toolkit
from tests.conftest import Server

pytestmark = pytest.mark.anyio


async def test_tools_follow_the_connected_products(atl: Atlassian, kit: Toolkit) -> None:
    names = [tool.name for tool in kit.tools]
    assert len(names) == len(set(names)) == 17
    assert all(tool.input_schema["type"] == "object" for tool in kit.tools)
    jira_only = Toolkit(jira=atl.jira)
    assert {tool.name.split("_")[0] for tool in jira_only.tools} == {"jira"}
    readers = Toolkit(jira=atl.jira, confluence=atl.confluence, read_only=True)
    assert [tool.name for tool in readers.tools] == [
        "jira_whoami",
        "jira_list_projects",
        "jira_list_issue_types",
        "jira_describe_fields",
        "jira_search_issues",
        "jira_get_issue",
        "jira_find_users",
        "confluence_list_spaces",
        "confluence_search_pages",
        "confluence_get_page",
    ]
    blocked = await readers.call("jira_create_issue", {})
    assert blocked.data["error"] == "invalid_arguments"
    assert "Unknown tool 'jira_create_issue'" in blocked.data["message"]


async def test_invalid_arguments_name_the_parameter(kit: Toolkit, server: Server) -> None:
    result = await kit.call("jira_get_issue", {"key": "SHOP-12", "coments": 3})
    assert result.is_error
    assert result.data == {
        "error": "invalid_arguments",
        "message": "coments: Extra inputs are not permitted",
        "hint": "Match the tool's input schema.",
    }
    assert not server.requests


async def test_attachments_need_an_upload_source(atl: Atlassian, server: Server) -> None:
    kit = Toolkit(jira=atl.jira)
    result = await kit.call("jira_attach_files", {"key": "SHOP-12", "attachments": ["a.png"]})
    assert result.data["error"] == "invalid_arguments"
    assert "no file source" in result.data["message"]
    assert not server.requests


@pytest.mark.parametrize(
    ("response", "kind", "error", "extra"),
    [
        (
            http.Response(400, json={"errors": {"summary": "Too long"}, "errorMessages": []}),
            "validation_failed",
            ValidationFailed,
            {"field_errors": {"summary": "Too long"}},
        ),
        (
            http.Response(401, json={"message": "Unauthorized; scope does not match"}),
            "insufficient_scope",
            InsufficientScope,
            {},
        ),
        (http.Response(403, json={"message": "No"}), "permission_denied", PermissionDenied, {}),
        (http.Response(404, json={"message": "No"}), "not_found", NotFound, {}),
        (
            http.Response(429, headers={"Retry-After": "600"}),
            "rate_limited",
            RateLimited,
            {"retry_after_seconds": 600.0},
        ),
        (http.Response(418, json={"message": "No"}), "atlassian_error", AtlassianError, {}),
    ],
)
async def test_failures_are_data_for_the_model(
    kit: Toolkit,
    server: Server,
    response: http.Response,
    kind: str,
    error: type[AtlassianError],
    extra: dict[str, Any],
) -> None:
    server.queue(response)
    result = await kit.call("jira_update_issue", {"key": "SHOP-12", "summary": "New"})
    assert result.is_error
    assert type(result.error) is error
    assert result.data["error"] == kind
    assert result.data["hint"]
    assert {key: result.data[key] for key in extra} == extra


async def test_server_errors_keep_their_exception(kit: Toolkit, server: Server) -> None:
    server.queue(*[http.Response(503, json={"message": "Down"})] * 4)
    result = await kit.call("jira_whoami")
    assert isinstance(result.error, ServerError)
    assert result.data["message"] == "Down"
    assert '"error": "atlassian_error"' in result.text
