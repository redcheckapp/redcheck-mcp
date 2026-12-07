"""The OAuth access token of the request being served, for RedCheckAPI over HTTP."""

from __future__ import annotations

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.lowlevel.server import request_ctx


def current_access_token() -> str | None:
    access = get_access_token()
    if access is not None:
        return access.token
    # The SDK's context var is set by HTTP middleware; a tool runs in the session's own task, where the request
    # it came in on is available instead.
    try:
        request = request_ctx.get().request
    except LookupError:
        return None
    user = request.scope.get("user") if request is not None and hasattr(request, "scope") else None
    access = getattr(user, "access_token", None)
    return access.token if access is not None else None
