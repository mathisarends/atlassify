import json
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import anyio
import anyio.lowlevel
import httpx2
import pytest
from jsonschema import Draft4Validator
from jsonschema.protocols import Validator

from atlassify import Atlassian, BasicTokenAuth, RetryPolicy

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name: str) -> dict[str, Any]:
    data = _read_fixture(name)
    assert isinstance(data, dict), f"{name} must be a JSON object"
    return data


def _read_fixture(name: str) -> dict[str, Any] | list[Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def schema() -> Validator:
    return Draft4Validator(fixture("adf-schema"))


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class Server:
    def __init__(self, schema: Validator) -> None:
        self.requests: list[httpx2.Request] = []
        self.pending: list[httpx2.Response] = []
        self.schema = schema

    def queue(
        self, *responses: str | dict[str, Any] | list[Any] | httpx2.Response
    ) -> None:
        for item in responses:
            if isinstance(item, str):
                item = _read_fixture(item)
            if isinstance(item, (dict, list)):
                item = httpx2.Response(200, json=item)
            self.pending.append(item)

    async def handle(self, request: httpx2.Request) -> httpx2.Response:
        await anyio.lowlevel.checkpoint()
        self.requests.append(request)
        assert request.headers["authorization"] == "Basic YTpi"
        assert request.headers["accept"] == "application/json"
        assert request.url.host == "example.atlassian.net"
        assert request.url.scheme == "https"
        if request.headers.get("content-type", "").startswith("application/json"):
            data = json.loads(request.content)
            body = data.get("body") or data.get("fields", {}).get("description")
            if body is not None:
                if body.get("representation") == "atlas_doc_format":
                    body = json.loads(body["value"])
                self.schema.validate(body)
        assert self.pending, f"Unexpected request {request}"
        return self.pending.pop(0)

    @property
    def routes(self) -> list[tuple[str, str]]:
        return [(r.method, r.url.path) for r in self.requests]

    def payload(self, index: int = -1) -> dict[str, Any]:
        return json.loads(self.requests[index].content)


@pytest.fixture
def server(schema: Validator) -> Iterator[Server]:
    server = Server(schema)
    yield server
    assert not server.pending


@pytest.fixture
async def atl(server: Server) -> AsyncIterator[Atlassian]:
    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(server.handle)
    ) as client:
        async with Atlassian(
            site="example",
            auth=BasicTokenAuth("a", "b"),
            http_client=client,
            retry=RetryPolicy(base_delay_seconds=0),
        ) as atl:
            yield atl
        assert not client.is_closed


@pytest.fixture
def attachment(tmp_path: Path) -> Path:
    file = tmp_path / "log.txt"
    file.write_bytes(b"hello")
    return file
