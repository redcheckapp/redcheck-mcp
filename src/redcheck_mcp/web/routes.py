"""The sign-in routes: /login, /login/google and /consent, added to the FastMCP app as custom routes."""

from __future__ import annotations

import hmac
import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable

from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from ..auth.provider import FinishedSignIn, PendingSignIn, RedCheckOAuthProvider, SignInError
from . import pages

SIGN_IN_COOKIE = "rc_signin"
GOOGLE_CSRF_COOKIE = "g_csrf_token"

GOOGLE = "https://accounts.google.com/gsi/"
CONTENT_SECURITY_POLICY = (
    "default-src 'none'; "
    f"script-src {GOOGLE}client; "
    f"style-src 'unsafe-inline' {GOOGLE}style; "
    f"frame-src {GOOGLE}; "
    f"connect-src {GOOGLE}; "
    "img-src 'self' data: https://*.googleusercontent.com; "
    "base-uri 'none'; "
    "frame-ancestors 'none'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class LoginRateLimiter:
    """Failed logins per client IP, in memory: at most `limit` in any `window` seconds."""

    def __init__(self, limit: int = 10, window: float = 600.0, clock: Callable[[], float] = time.monotonic):
        self.limit = limit
        self.window = window
        self.clock = clock
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _recent(self, ip: str) -> deque[float]:
        failures = self._failures[ip]
        cutoff = self.clock() - self.window
        while failures and failures[0] <= cutoff:
            failures.popleft()
        return failures

    def blocked(self, ip: str) -> bool:
        blocked = len(self._recent(ip)) >= self.limit
        if not self._failures[ip]:
            del self._failures[ip]
        return blocked

    def record_failure(self, ip: str) -> None:
        self._recent(ip).append(self.clock())


def _html(content: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(content, status_code=status, headers=SECURITY_HEADERS)


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303, headers=SECURITY_HEADERS)


def _client_ip(request: Request) -> str:
    # Behind a proxy, uvicorn sets this from X-Forwarded-For for the addresses in FORWARDED_ALLOW_IPS.
    return request.client.host if request.client else "unknown"


def _form_value(form, key: str) -> str:
    value = form.get(key)
    return value if isinstance(value, str) else ""


def register(mcp: FastMCP, provider: RedCheckOAuthProvider, *, google_client_id: str | None = None,
             rate_limiter: LoginRateLimiter | None = None) -> None:
    limiter = rate_limiter or LoginRateLimiter()
    google_login_uri = f"{provider.public_url}/login/google"

    def login(request: Request, sign_in: PendingSignIn, error: str | None = None, status: int = 200) -> Response:
        lang = pages.language(request.headers.get("accept-language"))
        response = _html(pages.login_page(
            lang, request_id=sign_in.id, csrf=sign_in.csrf, client_name=sign_in.client_name, error=error,
            google_client_id=google_client_id, google_login_uri=google_login_uri,
        ), status)
        if google_client_id:
            # Google posts back to /login/google with no way to carry our request id, so it travels in a cookie.
            # SameSite=None because that POST comes from accounts.google.com, which requires Secure (browsers
            # accept Secure cookies on http://localhost too).
            response.set_cookie(SIGN_IN_COOKIE, sign_in.id, max_age=600, path="/login", httponly=True,
                                secure=True, samesite="none")
        return response

    def expired(request: Request) -> Response:
        return _html(pages.expired_page(pages.language(request.headers.get("accept-language"))), 400)

    def to_consent(request_id: str) -> Response:
        return _redirect(f"/consent?request={request_id}")

    def resume(request: Request, finished: FinishedSignIn) -> Response:
        """A form resubmitted after the user already decided: go where the first submit went. Approved with the
        code still unused means the browser lost that redirect, so send it again; once the client has its token,
        a second callback would only show an error there, so say it's done instead."""
        if not finished.approved or provider.code_unused(finished):
            return _redirect(finished.redirect_url)
        lang = pages.language(request.headers.get("accept-language"))
        return _html(pages.done_page(lang, client_name=finished.client_name))

    async def signed_in(request: Request, sign_in: PendingSignIn,
                        attempt: Callable[[], Awaitable[None]]) -> Response:
        ip = _client_ip(request)
        if limiter.blocked(ip):
            return login(request, sign_in, "error_rate", 429)
        try:
            await attempt()
        except SignInError as error:
            if error.kind == "credentials":
                limiter.record_failure(ip)
                return login(request, sign_in, "error_credentials", 401)
            return login(request, sign_in, "error_unavailable", 503)
        return to_consent(sign_in.id)

    @mcp.custom_route("/login", methods=["GET", "POST"])
    async def login_route(request: Request) -> Response:
        if request.method == "GET":
            request_id = request.query_params.get("request")
            sign_in = provider.sign_in(request_id)
            if sign_in:
                return to_consent(sign_in.id) if sign_in.jwt else login(request, sign_in)
            finished = provider.finished(request_id)
            return to_consent(finished.id) if finished else expired(request)
        form = await request.form()
        request_id = _form_value(form, "request")
        sign_in = provider.sign_in(request_id) or provider.finished(request_id)
        if not sign_in or not provider.csrf_matches(sign_in, form.get("csrf")):
            return expired(request)
        # Already past login (a resubmitted form): don't sign in again.
        if isinstance(sign_in, FinishedSignIn) or sign_in.jwt:
            return to_consent(sign_in.id)
        return await signed_in(request, sign_in, lambda: provider.login_with_password(
            sign_in, _form_value(form, "identifier"), _form_value(form, "password")))

    @mcp.custom_route("/login/google", methods=["POST"])
    async def google_route(request: Request) -> Response:
        form = await request.form()
        request_id = request.cookies.get(SIGN_IN_COOKIE)
        sign_in = provider.sign_in(request_id) or provider.finished(request_id)
        # Google's own CSRF check: the same random value in a cookie and in the posted form.
        cookie_token = request.cookies.get(GOOGLE_CSRF_COOKIE) or ""
        form_token = _form_value(form, GOOGLE_CSRF_COOKIE)
        if not sign_in or not google_client_id or not cookie_token \
                or not hmac.compare_digest(cookie_token.encode(), form_token.encode()):
            return expired(request)
        if isinstance(sign_in, FinishedSignIn) or sign_in.jwt:
            return to_consent(sign_in.id)
        return await signed_in(request, sign_in, lambda: provider.login_with_google(
            sign_in, _form_value(form, "credential")))

    @mcp.custom_route("/consent", methods=["GET", "POST"])
    async def consent_route(request: Request) -> Response:
        if request.method == "GET":
            request_id = request.query_params.get("request")
            sign_in = provider.sign_in(request_id)
            if not sign_in:
                finished = provider.finished(request_id)
                return resume(request, finished) if finished else expired(request)
            if not sign_in.jwt:
                return _redirect(f"/login?request={sign_in.id}")
            lang = pages.language(request.headers.get("accept-language"))
            return _html(pages.consent_page(
                lang, request_id=sign_in.id, csrf=sign_in.csrf, client_name=sign_in.client_name,
                username=sign_in.username, redirect_host=sign_in.redirect_host,
            ))
        form = await request.form()
        request_id = _form_value(form, "request")
        sign_in = provider.sign_in(request_id)
        if not sign_in:
            finished = provider.finished(request_id)
            if finished and provider.csrf_matches(finished, form.get("csrf")):
                return resume(request, finished)
            return expired(request)
        if not provider.csrf_matches(sign_in, form.get("csrf")) or not sign_in.jwt:
            return expired(request)
        if _form_value(form, "decision") == "allow":
            return _redirect(provider.approve(sign_in))
        return _redirect(provider.deny(sign_in))
