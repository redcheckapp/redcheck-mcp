"""OAuth sign-in, end to end over the ASGI app, with the fake RedCheck API behind it."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from redcheck_mcp import __main__ as entry
from redcheck_mcp.api import RedCheckAPI
from redcheck_mcp.auth.context import current_access_token
from redcheck_mcp.auth.provider import RedCheckOAuthProvider, is_allowed_redirect_uri
from redcheck_mcp.auth.store import AuthStore
from redcheck_mcp.server import create_server
from redcheck_mcp.web.routes import LoginRateLimiter

pytestmark = pytest.mark.anyio

PUBLIC_URL = "http://localhost:8000"
REDIRECT_URI = "https://claude.ai/api/mcp/auth_callback"
ISSUED = "rcm_issued-token"
CURRENT = {"id": 10, "name": "Claude", "username": "paco", "demo": False, "expiresAt": "2027-03-07T12:00:00"}


class Clock:
    """Real time plus an offset the tests can move forward."""

    def __init__(self):
        self.offset = 0.0

    def __call__(self) -> float:
        return time.time() + self.offset


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def backend(fake):
    fake.on("POST", "/auth/login", {"token": "jwt-1"})
    fake.on("POST", "/auth/google", {"token": "jwt-google"})
    fake.on("GET", "/users/profile", {"username": "paco", "email": "paco@example.com"})
    fake.on("POST", "/mcp-tokens", {"id": 10, "name": "Claude", "token": ISSUED,
                                    "createdAt": "2026-12-07T12:00:00", "expiresAt": "2027-03-07T12:00:00"}, 201)
    fake.on("GET", "/mcp-tokens/current", CURRENT)
    fake.on("DELETE", "/mcp-tokens/current", None, 204)
    fake.on("GET", "/subjects", [{"id": 1, "name": "Maths", "archived": False, "deleted": False}])
    return fake


@pytest.fixture
def provider(backend, tmp_path, clock) -> RedCheckOAuthProvider:
    api = RedCheckAPI("http://redcheck.test", current_access_token, transport=httpx.MockTransport(backend.handler))
    return RedCheckOAuthProvider(api, AuthStore(tmp_path), PUBLIC_URL, clock=clock)


@pytest.fixture
def mcp_server(provider):
    return create_server(provider.api, oauth=provider, google_client_id="google-client-id",
                         rate_limiter=LoginRateLimiter(limit=3))


@pytest.fixture
async def http(mcp_server):
    app = mcp_server.streamable_http_app()
    async with mcp_server.session_manager.run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=PUBLIC_URL) as client:
            yield client


# --- helpers ---

def pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


async def register(http, redirect_uris=(REDIRECT_URI,), name="Claude") -> httpx.Response:
    return await http.post("/register", json={
        "redirect_uris": list(redirect_uris), "client_name": name, "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
    })


async def start(http) -> dict:
    """Register a client and open a sign-in: returns client_id, verifier, request id and csrf."""
    client_id = (await register(http)).json()["client_id"]
    verifier, challenge = pkce()
    response = await http.get("/authorize", params={
        "response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT_URI,
        "code_challenge": challenge, "code_challenge_method": "S256", "state": "xyz",
    })
    assert response.status_code == 302, response.text
    location = response.headers["location"]
    assert location.startswith(f"{PUBLIC_URL}/login?request=")
    request_id = parse_qs(urlparse(location).query)["request"][0]
    page = await http.get("/login", params={"request": request_id})
    assert page.status_code == 200
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    return {"client_id": client_id, "verifier": verifier, "request": request_id, "csrf": csrf}


async def log_in(http, flow, password="secret") -> httpx.Response:
    return await http.post("/login", data={"request": flow["request"], "csrf": flow["csrf"],
                                           "identifier": "paco", "password": password})


async def allow(http, flow, decision="allow") -> httpx.Response:
    return await http.post("/consent", data={"request": flow["request"], "csrf": flow["csrf"],
                                             "decision": decision})


def code_of(response: httpx.Response) -> str:
    assert response.status_code == 303, response.text
    location = urlparse(response.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == REDIRECT_URI
    query = parse_qs(location.query)
    assert query["state"] == ["xyz"]
    return query["code"][0]


async def exchange(http, flow, code, verifier=None) -> httpx.Response:
    return await http.post("/token", data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT_URI,
        "client_id": flow["client_id"], "code_verifier": verifier or flow["verifier"],
    })


async def signed_in_token(http) -> tuple[dict, str]:
    flow = await start(http)
    await log_in(http, flow)
    response = await exchange(http, flow, code_of(await allow(http, flow)))
    assert response.status_code == 200, response.text
    return flow, response.json()["access_token"]


def mcp_headers(token: str | None, session: str | None = None) -> dict[str, str]:
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if session:
        headers["mcp-session-id"] = session
    return headers


def rpc_result(response: httpx.Response) -> dict:
    assert response.status_code == 200, response.text
    if response.headers.get("content-type", "").startswith("text/event-stream"):
        data = [line[5:].strip() for line in response.text.splitlines() if line.startswith("data:")]
        return json.loads(data[-1])
    return response.json()


async def call_tool(http, token: str, name: str, arguments: dict | None = None) -> dict:
    init = await http.post("/mcp", headers=mcp_headers(token), json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": "test", "version": "1"}},
    })
    rpc_result(init)
    session = init.headers.get("mcp-session-id")
    await http.post("/mcp", headers=mcp_headers(token, session),
                    json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    response = await http.post("/mcp", headers=mcp_headers(token, session), json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": arguments or {}},
    })
    return rpc_result(response)


# --- metadata and registration ---

async def test_metadata(http):
    server = (await http.get("/.well-known/oauth-authorization-server")).json()
    assert server["issuer"].rstrip("/") == PUBLIC_URL
    assert server["authorization_endpoint"] == f"{PUBLIC_URL}/authorize"
    assert server["registration_endpoint"] == f"{PUBLIC_URL}/register"
    assert server["revocation_endpoint"] == f"{PUBLIC_URL}/revoke"
    assert server["code_challenge_methods_supported"] == ["S256"]
    resource = (await http.get("/.well-known/oauth-protected-resource/mcp")).json()
    assert resource["resource"] == f"{PUBLIC_URL}/mcp"
    assert [url.rstrip("/") for url in resource["authorization_servers"]] == [PUBLIC_URL]


async def test_registration_accepts_https_and_loopback(http):
    assert (await register(http, [REDIRECT_URI, "http://127.0.0.1:33418/callback",
                                  "http://localhost:5173/cb"])).status_code == 201


@pytest.mark.parametrize("uri", ["http://evil.example/cb", "http://192.168.1.10/cb", "myapp://callback"])
async def test_registration_rejects_other_redirect_uris(http, uri):
    response = await register(http, [uri])
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_redirect_uri"


async def test_registered_clients_survive_a_restart(http, tmp_path):
    client_id = (await register(http)).json()["client_id"]
    restored = AuthStore(tmp_path).get_client(client_id)
    assert restored is not None and restored.client_name == "Claude"


def test_redirect_uri_rule():
    assert is_allowed_redirect_uri("https://chatgpt.com/connector_platform_oauth_redirect")
    assert is_allowed_redirect_uri("http://[::1]:8080/cb")
    assert not is_allowed_redirect_uri("http://localhost.evil.example/cb")
    assert not is_allowed_redirect_uri("javascript:alert(1)")


# --- the full flow ---

async def test_full_flow_issues_a_backend_mcp_token(http, backend):
    flow = await start(http)
    response = await log_in(http, flow)
    assert response.status_code == 303
    assert response.headers["location"] == f"/consent?request={flow['request']}"
    assert backend.last("POST", "/auth/login").body == {"emailOrUsername": "paco", "password": "secret"}

    consent = await http.get(response.headers["location"])
    assert "Claude" in consent.text and "paco" in consent.text and "claude.ai" in consent.text

    token = await exchange(http, flow, code_of(await allow(http, flow)))
    assert token.status_code == 200, token.text
    body = token.json()
    assert body["access_token"] == ISSUED
    assert body["token_type"] == "Bearer"
    assert body["expires_in"] > 0
    assert "refresh_token" not in body or body["refresh_token"] is None
    minted = backend.last("POST", "/mcp-tokens")
    assert minted.headers["authorization"] == "Bearer jwt-1"
    assert minted.body == {"name": "Claude"}


async def test_tool_calls_use_the_callers_token(http, backend):
    _, token = await signed_in_token(http)
    result = await call_tool(http, token, "list_subjects")
    assert "Maths" in json.dumps(result)
    assert backend.last("GET", "/subjects").headers["authorization"] == f"Bearer {ISSUED}"


async def test_tokens_are_checked_once_a_minute(http, backend, clock):
    _, token = await signed_in_token(http)
    await call_tool(http, token, "list_subjects")
    await call_tool(http, token, "list_subjects")
    assert len(backend.requests("GET", "/mcp-tokens/current")) == 1
    clock.offset += 61
    await call_tool(http, token, "list_subjects")
    assert len(backend.requests("GET", "/mcp-tokens/current")) == 2


async def test_mcp_without_a_token_is_401_with_resource_metadata(http):
    response = await http.post("/mcp", headers=mcp_headers(None),
                               json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert response.status_code == 401
    assert "resource_metadata" in response.headers["www-authenticate"]
    assert "/.well-known/oauth-protected-resource/mcp" in response.headers["www-authenticate"]


async def test_a_revoked_token_stops_working_after_the_cache(http, backend, clock):
    _, token = await signed_in_token(http)
    await call_tool(http, token, "list_subjects")
    backend.on("GET", "/mcp-tokens/current", {"status": 403, "detail": "Forbidden"}, 403)
    clock.offset += 61
    response = await http.post("/mcp", headers=mcp_headers(token),
                               json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert response.status_code == 401


async def test_unknown_tokens_never_reach_the_backend(http, backend):
    response = await http.post("/mcp", headers=mcp_headers("eyJ.not-ours"),
                               json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert response.status_code == 401
    assert not backend.requests("GET", "/mcp-tokens/current")


async def test_revoke_calls_the_backend(http, backend):
    flow, token = await signed_in_token(http)
    # The SDK's revocation form requires the client_secret field, even empty for a public client.
    response = await http.post("/revoke", data={"token": token, "client_id": flow["client_id"],
                                                "client_secret": ""})
    assert response.status_code == 200
    assert backend.last("DELETE", "/mcp-tokens/current").headers["authorization"] == f"Bearer {ISSUED}"


# --- failures ---

async def test_wrong_pkce_verifier_is_rejected(http):
    flow = await start(http)
    await log_in(http, flow)
    code = code_of(await allow(http, flow))
    response = await exchange(http, flow, code, verifier=pkce()[0])
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_grant"


async def test_a_code_works_once(http):
    flow = await start(http)
    await log_in(http, flow)
    code = code_of(await allow(http, flow))
    assert (await exchange(http, flow, code)).status_code == 200
    again = await exchange(http, flow, code)
    assert again.status_code == 400
    assert again.json()["error"] == "invalid_grant"


async def test_an_expired_code_is_rejected(http, clock, backend):
    flow = await start(http)
    await log_in(http, flow)
    code = code_of(await allow(http, flow))
    clock.offset += 601
    response = await exchange(http, flow, code)
    assert response.status_code == 400
    assert not backend.requests("POST", "/mcp-tokens")


async def test_an_expired_sign_in_shows_the_expired_page(http, clock):
    flow = await start(http)
    clock.offset += 601
    response = await log_in(http, flow)
    assert response.status_code == 400
    assert "expired" in response.text


async def test_deny_redirects_with_access_denied(http, backend):
    flow = await start(http)
    await log_in(http, flow)
    response = await allow(http, flow, decision="deny")
    assert response.status_code == 303
    query = parse_qs(urlparse(response.headers["location"]).query)
    assert query["error"] == ["access_denied"]
    assert query["state"] == ["xyz"]
    assert not backend.requests("POST", "/mcp-tokens")


async def test_wrong_password_shows_one_message(http, backend):
    backend.on("POST", "/auth/login", None, 403)
    flow = await start(http)
    response = await log_in(http, flow, password="wrong")
    assert response.status_code == 401
    assert "Wrong email, username or password." in response.text
    assert "location" not in response.headers


async def test_backend_down_is_not_a_wrong_password(http, backend):
    backend.on("POST", "/auth/login", {"detail": "boom"}, 500)
    flow = await start(http)
    response = await log_in(http, flow)
    assert response.status_code == 503
    assert "unavailable" in response.text


async def test_failed_logins_are_rate_limited(http, backend):
    backend.on("POST", "/auth/login", None, 401)
    flow = await start(http)
    for _ in range(3):
        assert (await log_in(http, flow, password="wrong")).status_code == 401
    response = await log_in(http, flow)
    assert response.status_code == 429
    assert len(backend.requests("POST", "/auth/login")) == 3


async def test_missing_csrf_is_refused(http, backend):
    flow = await start(http)
    response = await http.post("/login", data={"request": flow["request"], "identifier": "paco",
                                               "password": "secret"})
    assert response.status_code == 400
    assert not backend.requests("POST", "/auth/login")
    await log_in(http, flow)
    response = await http.post("/consent", data={"request": flow["request"], "decision": "allow"})
    assert response.status_code == 400


async def test_consent_needs_a_signed_in_user(http):
    flow = await start(http)
    response = await http.get("/consent", params={"request": flow["request"]})
    assert response.status_code == 303
    assert response.headers["location"] == f"/login?request={flow['request']}"
    assert (await allow(http, flow)).status_code == 400


async def test_google_sign_in(http, backend):
    flow = await start(http)
    response = await http.post("/login/google", data={"credential": "google-id-token",
                                                      "g_csrf_token": "double-submit"},
                               headers={"Cookie": f"rc_signin={flow['request']}; g_csrf_token=double-submit"})
    assert response.status_code == 303, response.text
    assert backend.last("POST", "/auth/google").body == {"idToken": "google-id-token"}
    token = await exchange(http, flow, code_of(await allow(http, flow)))
    assert backend.last("POST", "/mcp-tokens").headers["authorization"] == "Bearer jwt-google"
    assert token.status_code == 200


async def test_google_sign_in_needs_the_double_submit_token(http, backend):
    flow = await start(http)
    response = await http.post("/login/google", data={"credential": "x", "g_csrf_token": "other"},
                               headers={"Cookie": f"rc_signin={flow['request']}; g_csrf_token=one"})
    assert response.status_code == 400
    assert not backend.requests("POST", "/auth/google")


async def test_pages_cannot_be_framed_and_speak_spanish(http):
    flow = await start(http)
    page = await http.get("/login", params={"request": flow["request"]},
                          headers={"Accept-Language": "es-ES,es;q=0.9"})
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert page.headers["x-frame-options"] == "DENY"
    assert page.headers["cache-control"] == "no-store"
    assert "Inicia sesión en RedCheck" in page.text
    assert 'data-client_id="google-client-id"' in page.text


async def test_pages_escape_the_client_name(http):
    client_id = (await register(http, name='<script>alert("x")</script>')).json()["client_id"]
    _, challenge = pkce()
    response = await http.get("/authorize", params={
        "response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT_URI,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })
    page = await http.get(response.headers["location"].removeprefix(PUBLIC_URL))
    assert "<script>alert" not in page.text
    assert "&lt;script&gt;" in page.text


# --- resubmitted forms (specs/sign-in-resubmit.md) ---

async def test_double_allow_before_the_exchange_sends_the_same_code(http, backend):
    flow = await start(http)
    await log_in(http, flow)
    first, second = await allow(http, flow), await allow(http, flow)
    assert first.headers["location"] == second.headers["location"]
    code = code_of(second)
    assert (await exchange(http, flow, code)).status_code == 200
    assert (await exchange(http, flow, code)).status_code == 400
    assert len(backend.requests("POST", "/mcp-tokens")) == 1


async def test_allow_again_after_the_exchange_shows_done(http):
    flow = await start(http)
    await log_in(http, flow)
    assert (await exchange(http, flow, code_of(await allow(http, flow)))).status_code == 200
    again = await allow(http, flow)
    assert again.status_code == 200
    assert "location" not in again.headers
    assert "RedCheck is connected to Claude. You can close this tab." in again.text
    assert again.headers["cache-control"] == "no-store"


async def test_consent_get_after_approval_behaves_like_the_post(http):
    flow = await start(http)
    await log_in(http, flow)
    code = code_of(await allow(http, flow))
    page = await http.get("/consent", params={"request": flow["request"]})
    assert code_of(page) == code
    await exchange(http, flow, code)
    page = await http.get("/consent", params={"request": flow["request"]},
                          headers={"Accept-Language": "es-ES"})
    assert page.status_code == 200
    assert "RedCheck ya está conectado a Claude." in page.text


async def test_double_deny_sends_the_same_error(http, backend):
    flow = await start(http)
    await log_in(http, flow)
    first = await allow(http, flow, decision="deny")
    second = await allow(http, flow, decision="deny")
    assert second.status_code == 303
    assert first.headers["location"] == second.headers["location"]
    assert parse_qs(urlparse(second.headers["location"]).query)["error"] == ["access_denied"]
    assert not backend.requests("POST", "/mcp-tokens")


async def test_login_again_goes_to_consent_without_signing_in(http, backend):
    flow = await start(http)
    await log_in(http, flow)
    again = await log_in(http, flow)
    assert again.status_code == 303
    assert again.headers["location"] == f"/consent?request={flow['request']}"
    code_of(await allow(http, flow))
    after = await log_in(http, flow)
    assert after.headers["location"] == f"/consent?request={flow['request']}"
    assert len(backend.requests("POST", "/auth/login")) == 1


async def test_resubmit_with_a_wrong_csrf_is_expired(http):
    flow = await start(http)
    await log_in(http, flow)
    code_of(await allow(http, flow))
    response = await http.post("/consent", data={"request": flow["request"], "csrf": "wrong",
                                                 "decision": "allow"})
    assert response.status_code == 400
    assert "expired" in response.text


async def test_finished_sign_ins_are_forgotten_after_ten_minutes(http, clock):
    flow = await start(http)
    await log_in(http, flow)
    code_of(await allow(http, flow))
    clock.offset += 601
    response = await allow(http, flow)
    assert response.status_code == 400
    assert "expired" in response.text


# --- configuration ---

def test_http_needs_a_public_url(monkeypatch, capsys):
    monkeypatch.setenv("REDCHECK_API_URL", "http://redcheck.test")
    monkeypatch.delenv("MCP_PUBLIC_URL", raising=False)
    assert entry.main([]) == 2
    assert "MCP_PUBLIC_URL" in capsys.readouterr().err


def test_stdio_still_uses_the_configured_token(monkeypatch):
    monkeypatch.setenv("REDCHECK_API_URL", "http://redcheck.test")
    monkeypatch.setenv("REDCHECK_API_TOKEN", "local-token")
    built = {}

    class Stub:
        def run(self, transport):
            built["transport"] = transport

    def fake_create_server(api, **kwargs):
        built["api"], built["kwargs"] = api, kwargs
        return Stub()

    monkeypatch.setattr(entry, "create_server", fake_create_server)
    assert entry.main(["--stdio"]) == 0
    assert built["transport"] == "stdio"
    assert built["api"]._token() == "local-token"
    assert "oauth" not in built["kwargs"]


def test_http_ignores_the_configured_token(monkeypatch, tmp_path):
    monkeypatch.setenv("REDCHECK_API_URL", "http://redcheck.test")
    monkeypatch.setenv("REDCHECK_API_TOKEN", "local-token")
    monkeypatch.setenv("MCP_PUBLIC_URL", PUBLIC_URL)
    monkeypatch.setenv("MCP_DATA_DIR", str(tmp_path))
    built = {}

    class Stub:
        def run(self, transport):
            built["transport"] = transport

    def fake_create_server(api, **kwargs):
        built["api"], built["kwargs"] = api, kwargs
        return Stub()

    monkeypatch.setattr(entry, "create_server", fake_create_server)
    assert entry.main([]) == 0
    assert built["transport"] == "streamable-http"
    assert built["api"]._token() is None  # no request in progress, so no token
    assert isinstance(built["kwargs"]["oauth"], RedCheckOAuthProvider)
