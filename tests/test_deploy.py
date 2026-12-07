"""What the container needs: a health check, and Host checking when listening on 0.0.0.0."""

from __future__ import annotations

import httpx
import pytest

from redcheck_mcp.api import RedCheckAPI
from redcheck_mcp.auth.context import current_access_token
from redcheck_mcp.auth.provider import RedCheckOAuthProvider
from redcheck_mcp.auth.store import AuthStore
from redcheck_mcp.server import create_server, transport_security

pytestmark = pytest.mark.anyio

PUBLIC_URL = "https://mcp.example.com"
TOKEN = "rcm_container-token"
INITIALIZE = {
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
}


@pytest.fixture
def container_server(fake, tmp_path):
    fake.on("GET", "/mcp-tokens/current",
            {"id": 1, "name": "Claude", "username": "paco", "demo": False, "expiresAt": "2027-03-07T12:00:00"})
    api = RedCheckAPI("http://backend:8080", current_access_token, transport=httpx.MockTransport(fake.handler))
    provider = RedCheckOAuthProvider(api, AuthStore(tmp_path), PUBLIC_URL)
    return create_server(api, host="0.0.0.0", oauth=provider)


async def request(server, method: str, path: str, *, host: str, **kwargs) -> httpx.Response:
    app = server.streamable_http_app()
    async with server.session_manager.run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f"http://{host}") as client:
            return await client.request(method, path, **kwargs)


def mcp_headers() -> dict[str, str]:
    return {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
            "Authorization": f"Bearer {TOKEN}"}


async def test_health_needs_no_token_and_no_backend(container_server, fake):
    response = await request(container_server, "GET", "/health", host="127.0.0.1:8000")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert fake.sent == []


async def test_health_without_oauth(api, fake):
    response = await request(create_server(api), "GET", "/health", host="127.0.0.1:8000")
    assert response.status_code == 200
    assert fake.sent == []


async def test_the_public_host_is_accepted_on_0_0_0_0(container_server):
    response = await request(container_server, "POST", "/mcp", host="mcp.example.com",
                             headers=mcp_headers(), json=INITIALIZE)
    assert response.status_code == 200, response.text


async def test_other_hosts_are_refused_on_0_0_0_0(container_server):
    response = await request(container_server, "POST", "/mcp", host="evil.example",
                             headers=mcp_headers(), json=INITIALIZE)
    assert response.status_code == 421


def test_host_checking_rules():
    assert transport_security("0.0.0.0", None) is None  # no public URL: FastMCP's default
    local = transport_security("127.0.0.1", None)
    assert local is not None and "mcp.example.com" not in local.allowed_hosts
    public = transport_security("0.0.0.0", PUBLIC_URL)
    assert public is not None and public.enable_dns_rebinding_protection
    assert "mcp.example.com" in public.allowed_hosts
    assert "127.0.0.1:*" in public.allowed_hosts
