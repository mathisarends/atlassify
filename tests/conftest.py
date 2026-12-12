import json
from pathlib import Path

import anyio
import anyio.lowlevel
import httpx2
import pytest
from jsonschema import Draft4Validator

from atlassify import Atlassian, BasicTokenAuth, RetryPolicy

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def schema():
    return Draft4Validator(fixture("adf-schema"))


@pytest.fixture
def anyio_backend():
    return "asyncio"


class Server:
    def __init__(self, schema):
        self.requests = []
        self.pending = []
        self.schema = schema

    def queue(self, *responses):
        for item in responses:
            if isinstance(item, str):
                item = fixture(item)
            if isinstance(item, (dict, list)):
                item = httpx2.Response(200, json=item)
            self.pending.append(item)

    async def handle(self, request):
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
    def routes(self):
        return [(r.method, r.url.path) for r in self.requests]

    def payload(self, index=-1):
        return json.loads(self.requests[index].content)


@pytest.fixture
def server(schema):
    server = Server(schema)
    yield server
    assert not server.pending


@pytest.fixture
async def atl(server):
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(server.handle)) as client:
        async with Atlassian(
            site="example",
            auth=BasicTokenAuth("a", "b"),
            http_client=client,
            retry=RetryPolicy(base_delay=0),
        ) as atl:
            yield atl
        assert not client.is_closed


@pytest.fixture
def attachment(tmp_path):
    file = tmp_path / "log.txt"
    file.write_bytes(b"hello")
    return file
