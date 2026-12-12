from typing import Any

import httpx2 as http
import pytest

from atlassify.tools import Toolkit
from tests.conftest import Server, fixture

pytestmark = pytest.mark.anyio
ISSUE = "/rest/api/3/issue"
KEY = ISSUE + "/SHOP-12"
META = ISSUE + "/createmeta/SHOP/issuetypes"
MEDIA = "6e7c7f2c-dd7a-499c-bceb-6f32bfbf30b5"
URL = "https://example.atlassian.net/browse/SHOP-12"
REDIRECT = http.Response(
    303, headers={"Location": f"https://api.media.atlassian.com/file/{MEDIA}/binary?token=t"}
)
UPLOADED = [{"id": "91", "filename": "shot.png"}, {"id": "92", "filename": "run.mp4"}]
TICKET: dict[str, Any] = {
    "project": "SHOP",
    "issue_type": "Bug",
    "summary": "Coupon field is hard to find",
    "description": "Users **missed** it.\n\n![Cart](shot.png)",
    "fields": {"Severity": "high"},
}


def media_ids(document: dict[str, Any]) -> list[str]:
    return [
        block["content"][0]["attrs"]["id"]
        for block in document["content"]
        if block["type"] == "mediaSingle"
    ]


async def test_create_issue_shows_referenced_attachments(kit: Toolkit, server: Server) -> None:
    server.queue(
        "jira/types", "jira/fields", "jira/created", UPLOADED, REDIRECT, http.Response(204)
    )
    result = await kit.call("jira_create_issue", {**TICKET, "attachments": ["shot.png", "run.mp4"]})
    assert result.data == {
        "key": "SHOP-12",
        "url": URL,
        "created": True,
        "attachments": ["shot.png", "run.mp4"],
    }
    assert server.routes == [
        ("GET", META),
        ("GET", META + "/1"),
        ("POST", ISSUE),
        ("POST", KEY + "/attachments"),
        ("GET", "/rest/api/3/attachment/content/91"),
        ("PUT", KEY),
    ]
    created = server.payload(2)["fields"]
    assert created["customfield_10042"] == {"id": "2"}
    assert media_ids(created["description"]) == []
    assert b'filename="run.mp4"\r\nContent-Type: video/mp4' in server.requests[3].content
    assert media_ids(server.payload()["fields"]["description"]) == [MEDIA]


async def test_create_issue_reports_a_failed_upload(kit: Toolkit, server: Server) -> None:
    server.queue(
        "jira/types", "jira/fields", "jira/created", http.Response(413, json={"message": "Too big"})
    )
    result = await kit.call("jira_create_issue", {**TICKET, "attachments": ["run.mp4"]})
    assert not result.is_error
    assert result.data == {
        "key": "SHOP-12",
        "url": URL,
        "created": True,
        "attachment_error": "Too big",
    }


async def test_create_issue_returns_an_open_duplicate(kit: Toolkit, server: Server) -> None:
    server.queue("jira/search")
    arguments = {**TICKET, "dedupe_key": "checkout/coupon", "attachments": ["shot.png"]}
    result = await kit.call("jira_create_issue", arguments)
    assert result.data == {"key": "SHOP-12", "url": URL, "created": False}
    assert server.routes == [("GET", "/rest/api/3/search/jql")]


async def test_create_issue_checks_files_before_writing(kit: Toolkit, server: Server) -> None:
    result = await kit.call("jira_create_issue", {**TICKET, "attachments": ["../secret.txt"]})
    assert result.data["error"] == "invalid_arguments"
    assert not server.requests


async def test_get_issue_renders_markdown(kit: Toolkit, server: Server) -> None:
    issue = fixture("jira/issue")
    issue["fields"] |= {
        "status": {"name": "To Do"},
        "attachment": [{"id": "91", "filename": "shot.png"}],
    }
    newest = {
        **fixture("jira/comment"),
        "id": "24",
        "author": {"accountId": "a", "displayName": "Ann"},
    }
    server.queue(issue, {"comments": [newest, fixture("jira/comment")], "total": 2})
    result = await kit.call("jira_get_issue", {"key": "SHOP-12", "comments": 2})
    assert result.data == {
        "key": "SHOP-12",
        "url": URL,
        "summary": "Coupon",
        "status": "To Do",
        "type": "Bug",
        "assignee": "Dev",
        "priority": None,
        "labels": ["ux"],
        "parent": None,
        "description": "Checkout",
        "attachments": ["shot.png"],
        "comments": [
            {"author": None, "created": None, "body": "Checkout"},
            {"author": "Ann", "created": None, "body": "Checkout"},
        ],
    }
    assert server.requests[1].url.params["orderBy"] == "-created"


async def test_update_issue_changes_only_passed_fields(kit: Toolkit, server: Server) -> None:
    server.queue(http.Response(204))
    arguments = {"key": "SHOP-12", "description": "New *text*", "assignee_account_id": None}
    result = await kit.call("jira_update_issue", arguments)
    assert result.data == {"key": "SHOP-12", "url": URL, "updated": True}
    fields = server.payload()["fields"]
    assert fields.keys() == {"description", "assignee"}
    assert fields["assignee"] is None
    assert fields["description"]["content"][0]["content"][1]["marks"] == [{"type": "em"}]
    empty = await kit.call("jira_update_issue", {"key": "SHOP-12"})
    assert empty.data["message"] == "Pass at least one field to change"


async def test_comment_with_an_unreferenced_attachment(kit: Toolkit, server: Server) -> None:
    server.queue(UPLOADED[:1], "jira/comment")
    arguments = {"key": "SHOP-12", "body": "See the *attachment*.", "attachments": ["shot.png"]}
    result = await kit.call("jira_add_comment", arguments)
    assert result.data == {
        "key": "SHOP-12",
        "comment_id": "23",
        "url": URL,
        "attachments": ["shot.png"],
    }
    assert server.routes == [("POST", KEY + "/attachments"), ("POST", KEY + "/comment")]


async def test_comment_keeps_the_file_when_media_lookup_fails(kit: Toolkit, server: Server) -> None:
    server.queue(UPLOADED[:1], http.Response(404, json={"message": "gone"}), "jira/comment")
    arguments = {"key": "SHOP-12", "body": "![Cart](shot.png)", "attachments": ["shot.png"]}
    result = await kit.call("jira_add_comment", arguments)
    assert not result.is_error
    assert server.payload()["body"]["content"] == [
        {"type": "paragraph", "content": [{"type": "text", "text": "Cart"}]}
    ]


@pytest.mark.parametrize(
    ("name", "arguments", "responses", "data"),
    [
        (
            "jira_whoami",
            {},
            [{"accountId": "abc", "displayName": "Dev"}],
            {"account_id": "abc", "display_name": "Dev"},
        ),
        (
            "jira_list_projects",
            {"limit": 1},
            [{"values": [{"key": "SHOP", "name": "Shop"}, {"key": "DOCS", "name": "Docs"}]}],
            {"projects": [{"key": "SHOP", "name": "Shop"}]},
        ),
        (
            "jira_list_issue_types",
            {"project": "SHOP"},
            ["jira/types"],
            {"issue_types": [{"id": "1", "name": "Bug", "subtask": False}]},
        ),
        (
            "jira_search_issues",
            {"jql": "project = SHOP"},
            [{"issues": [fixture("jira/issue")]}],
            {
                "issues": [
                    {
                        "key": "SHOP-12",
                        "url": URL,
                        "summary": "Coupon",
                        "status": None,
                        "type": "Bug",
                        "assignee": "Dev",
                    }
                ]
            },
        ),
        (
            "jira_find_users",
            {"project": "SHOP", "query": "de"},
            [[{"accountId": "abc", "displayName": "Dev"}, {"accountId": "x", "active": False}]],
            {"users": [{"account_id": "abc", "display_name": "Dev"}]},
        ),
        (
            "jira_attach_files",
            {"key": "SHOP-12", "attachments": ["shot.png"]},
            [UPLOADED[:1]],
            {"key": "SHOP-12", "attachments": ["shot.png"]},
        ),
        (
            "jira_transition_issue",
            {"key": "SHOP-12", "to": "Done"},
            [
                {"transitions": [{"id": "21", "name": "Finish", "to": {"name": "Done"}}]},
                http.Response(204),
            ],
            {"key": "SHOP-12", "status": "Done"},
        ),
        (
            "jira_link_issues",
            {"outward_key": "SHOP-1", "inward_key": "SHOP-2", "link_type": "Blocks"},
            [http.Response(201)],
            {"linked": ["SHOP-1", "SHOP-2"], "link_type": "Blocks"},
        ),
    ],
)
async def test_tool_output(
    kit: Toolkit,
    server: Server,
    name: str,
    arguments: dict[str, Any],
    responses: list[Any],
    data: dict[str, Any],
) -> None:
    server.queue(*responses)
    result = await kit.call(name, arguments)
    assert result.data == data
    assert not result.is_error


async def test_describe_fields_lists_requirements(kit: Toolkit, server: Server) -> None:
    server.queue("jira/types", "jira/fields")
    result = await kit.call("jira_describe_fields", {"project": "SHOP", "issue_type": "Bug"})
    fields = {field["name"]: field for field in result.data["fields"]}
    assert fields["Severity"] == {
        "id": "customfield_10042",
        "name": "Severity",
        "required": True,
        "type": "option",
        "allowed_values": ["High", "Low"],
    }
    assert fields["Reporter"]["required"] is False
    assert fields["Areas"]["type"] == "option"
