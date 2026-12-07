"""A fake RedCheck API (httpx.MockTransport) and helpers to call the server's tools."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest

from redcheck_mcp.api import RedCheckAPI
from redcheck_mcp.server import create_server


@dataclass
class Sent:
    method: str
    path: str
    params: dict[str, str]
    body: Any
    headers: httpx.Headers


@dataclass
class FakeAPI:
    """Routes '(METHOD, path)' to (status, body). A list of responses is served in order, the last one repeating."""

    routes: dict[tuple[str, str], Any] = field(default_factory=dict)
    sent: list[Sent] = field(default_factory=list)

    def on(self, method: str, path: str, body: Any = None, status: int = 200) -> FakeAPI:
        self.routes[(method, path)] = [(status, body)]
        return self

    def then(self, method: str, path: str, body: Any = None, status: int = 200) -> FakeAPI:
        self.routes.setdefault((method, path), []).append((status, body))
        return self

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.sent.append(Sent(request.method, request.url.path, dict(request.url.params), body, request.headers))
        responses = self.routes.get((request.method, request.url.path))
        if not responses:
            return httpx.Response(404, json={"title": "Not Found", "status": 404, "detail": "No such route in the fake"})
        status, payload = responses.pop(0) if len(responses) > 1 else responses[0]
        if payload is None:
            return httpx.Response(status)
        if isinstance(payload, str):
            return httpx.Response(status, text=payload)
        return httpx.Response(status, json=payload)

    def requests(self, method: str, path: str) -> list[Sent]:
        return [s for s in self.sent if s.method == method and s.path == path]

    def last(self, method: str, path: str) -> Sent:
        found = self.requests(method, path)
        assert found, f"no {method} {path} was sent; sent: {[(s.method, s.path) for s in self.sent]}"
        return found[-1]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def fake() -> FakeAPI:
    return FakeAPI()


@pytest.fixture
def api(fake: FakeAPI) -> RedCheckAPI:
    return RedCheckAPI("http://redcheck.test", "test-token", transport=httpx.MockTransport(fake.handler))


@pytest.fixture
def server(api: RedCheckAPI):
    return create_server(api, ai_poll_interval=0, ai_timeout=0.05)


async def call(server, name: str, args: dict[str, Any] | None = None) -> Any:
    """Call a tool and return its JSON result."""
    result = await server.call_tool(name, args or {})
    blocks = result[0] if isinstance(result, tuple) else result
    return json.loads(blocks[0].text)


SUBJECTS = [
    {"id": 1, "name": "Maths", "description": "Algebra", "deleted": False, "archived": False},
    {"id": 2, "name": "Work", "description": None, "deleted": False, "archived": True},
]


def task(id: int, subject_id: int = 1, **fields: Any) -> dict[str, Any]:
    return {"id": id, "title": f"Task {id}", "description": None, "assignedDate": "2026-12-01T09:00:00",
            "deadline": None, "completedDate": None, "deleted": False, "completed": False, "overdue": False,
            "subjectId": subject_id, "priority": "MEDIUM", **fields}
