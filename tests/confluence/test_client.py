from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx2 as http
import pytest

from atlassify import Atlassian, PermissionDenied, adf
from atlassify.confluence import PageCreate, PageUpdate
from tests.conftest import Server, fixture

pytestmark = pytest.mark.anyio
SPACES = "/wiki/api/v2/spaces"
PAGES = "/wiki/api/v2/pages"
PAGE = PAGES + "/12"
UPLOAD = "/wiki/rest/api/content/12/child/attachment"


@pytest.mark.parametrize(
    ("op", "method", "path"),
    [
        ("spaces", "GET", SPACES),
        ("create", "POST", PAGES),
        ("get", "GET", PAGE),
        ("update", "PUT", PAGE),
        ("children", "GET", PAGE + "/children"),
        ("upload", "PUT", UPLOAD),
        ("upsert", "GET", PAGES),
    ],
)
async def test_endpoint_errors(
    atl: Atlassian,
    server: Server,
    op: str,
    method: str,
    path: str,
    body: adf.Doc,
    attachment: Path,
) -> None:
    conf = atl.confluence
    server.queue(http.Response(403, json=fixture("confluence/error")))
    calls: dict[str, Callable[[], Awaitable[object]]] = {
        "spaces": lambda: conf.spaces.get_by_key("DENIED"),
        "get": lambda: conf.pages.get("12"),
        "create": lambda: conf.pages.create(
            PageCreate(space_id="7", title="Page", body=body)
        ),
        "update": lambda: conf.pages.update(
            "12", PageUpdate(title="Page", body=body, version=5)
        ),
        "children": lambda: anext(conf.pages.children("12")),
        "upload": lambda: conf.attachments.upload("12", [attachment]),
        "upsert": lambda: conf.pages.upsert("7", "Report", body),
    }
    with pytest.raises(PermissionDenied, match="Access denied") as ctx:
        await calls[op]()
    assert ctx.value.body == fixture("confluence/error")
    assert server.routes == [(method, path)]
