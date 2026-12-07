"""Builds the MCP server: every tool, resource and prompt, on top of one API client.

With an OAuth provider (over HTTP) the server is also its own authorization server: it serves the OAuth metadata,
/authorize, /token, /register and /revoke (from the MCP SDK), the sign-in pages, and requires a token on /mcp.
"""

from __future__ import annotations

from urllib.parse import urlparse

from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import prompts, resources
from .api import RedCheckAPI
from .auth.provider import RedCheckOAuthProvider
from .tools import ai, calendar, notes, overview, routines, subjects, tasks
from .web import routes as web_routes
from .web.routes import LoginRateLimiter

INSTRUCTIONS = """\
RedCheck is the user's planner: subjects, tasks, routines, calendar events and Markdown notes, plus SmartCheck AI \
for a daily plan. Start with get_overview. All dates and times are local to Europe/Madrid. Tools that act on one \
task need its id and its subjectId, both returned by every listing. Never create a subject the user didn't ask \
for, and confirm before deleting anything. The resource redcheck://guide explains how RedCheck works."""

LOCAL_HOSTS = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
LOCAL_ORIGINS = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]


def auth_settings(public_url: str) -> AuthSettings:
    return AuthSettings(
        issuer_url=public_url,
        resource_server_url=f"{public_url}/mcp",
        # Tokens are backend MCP tokens, checked against the backend; they aren't bound to a resource.
        validate_token_resource=False,
        client_registration_options=ClientRegistrationOptions(enabled=True),
        revocation_options=RevocationOptions(enabled=True),
    )


def transport_security(host: str, public_url: str | None) -> TransportSecuritySettings | None:
    """Which Host headers the server accepts (DNS rebinding protection).

    FastMCP only turns it on when bound to localhost. With a public URL it stays on whatever the bind address (in
    the container the server listens on 0.0.0.0): the public host plus the localhost ones. Without a public URL and
    bound elsewhere, FastMCP's default (off) is kept.
    """
    if host not in ("127.0.0.1", "localhost", "::1") and not public_url:
        return None
    hosts, origins = list(LOCAL_HOSTS), list(LOCAL_ORIGINS)
    if public_url:
        parsed = urlparse(public_url)
        if parsed.netloc and not any(parsed.netloc.startswith(h.split(":")[0]) for h in LOCAL_HOSTS):
            hosts.append(parsed.netloc)
            origins.append(f"{parsed.scheme}://{parsed.netloc}")
    return TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hosts,
                                     allowed_origins=origins)


def create_server(api: RedCheckAPI, *, host: str = "127.0.0.1", port: int = 8000,
                  ai_poll_interval: float = 3.0, ai_timeout: float = 60.0,
                  oauth: RedCheckOAuthProvider | None = None, google_client_id: str | None = None,
                  rate_limiter: LoginRateLimiter | None = None) -> FastMCP:
    public_url = oauth.public_url if oauth else None
    mcp = FastMCP(
        "RedCheck",
        instructions=INSTRUCTIONS,
        host=host,
        port=port,
        transport_security=transport_security(host, public_url),
        auth=auth_settings(public_url) if public_url else None,
        auth_server_provider=oauth,
    )
    for module in (overview, tasks, subjects, routines, calendar, notes):
        module.register(mcp, api)
    ai.register(mcp, api, poll_interval=ai_poll_interval, timeout=ai_timeout)
    resources.register(mcp, api)
    prompts.register(mcp)
    if oauth:
        web_routes.register(mcp, oauth, google_client_id=google_client_id, rate_limiter=rate_limiter)

    # For the container health check: no token, and no call to the backend (a backend outage shouldn't get this
    # container restarted).
    @mcp.custom_route("/health", methods=["GET"])
    async def health(request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    return mcp
