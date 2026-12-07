"""The OAuth authorization server: the MCP SDK's provider protocol, backed by RedCheck's API.

Flow: /authorize opens a pending sign-in and sends the browser to our /login page. The user signs in there
(password or Google, both checked by the backend, which returns its web JWT) and approves on /consent, which
issues a one-time code holding that JWT. At /token the code becomes a backend MCP token (POST /mcp-tokens), which
is the access token the client gets. The JWT is then dropped: it is never written anywhere.

Pending sign-ins, codes and finished sign-ins (for resubmitted forms) live in memory for 10 minutes. Registered clients, and which client each token was
issued to, are kept in SQLite (AuthStore). There are no refresh tokens: when an MCP token expires (90 days, 24 h
for demo accounts) or is revoked in the web app, the client signs in again.
"""

from __future__ import annotations

import hmac
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from ipaddress import ip_address
from typing import Any

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

from ..api import RedCheckAPI, RedCheckError
from ..times import TZ
from .store import AuthStore, token_hash

MCP_TOKEN_PREFIX = "rcm_"
SIGN_IN_TTL = 600.0
CODE_TTL = 600.0
TOKEN_CACHE_TTL = 60.0
TOKEN_CACHE_MAX = 10_000
DEFAULT_CLIENT_NAME = "MCP client"


class SignInError(Exception):
    """A failed sign-in step. `kind` is 'credentials' or 'unavailable'; the page shows a fixed message for each."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


@dataclass
class PendingSignIn:
    id: str
    csrf: str
    client_id: str
    client_name: str
    params: AuthorizationParams
    expires_at: float
    jwt: str | None = None
    username: str | None = None

    @property
    def redirect_host(self) -> str:
        return self.params.redirect_uri.host or ""


@dataclass
class FinishedSignIn:
    """A sign-in the user already approved or denied, kept so a resubmitted form (double click, reload, back
    button) lands where the first submit did instead of on the expired page. Never holds the JWT."""
    id: str
    csrf: str
    client_name: str
    approved: bool
    redirect_url: str
    code: str | None
    expires_at: float


class RedCheckAuthorizationCode(AuthorizationCode):
    jwt: str  # in memory only, for at most CODE_TTL


def is_allowed_redirect_uri(uri: str) -> bool:
    """https anywhere, or http on a loopback host (desktop and CLI clients listen on localhost)."""
    from urllib.parse import urlparse

    parsed = urlparse(uri)
    if parsed.scheme == "https":
        return bool(parsed.hostname)
    if parsed.scheme != "http" or not parsed.hostname:
        return False
    if parsed.hostname == "localhost":
        return True
    try:
        return ip_address(parsed.hostname).is_loopback
    except ValueError:
        return False


def epoch_of(local: str) -> int:
    """The backend's Europe/Madrid timestamp without offset -> seconds since the epoch."""
    moment = datetime.fromisoformat(local)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=TZ)
    return int(moment.timestamp())


class RedCheckOAuthProvider:
    def __init__(self, api: RedCheckAPI, store: AuthStore, public_url: str, *,
                 clock: Callable[[], float] = time.time):
        self.api = api
        self.store = store
        self.public_url = public_url.rstrip("/")
        self.clock = clock
        self._sign_ins: dict[str, PendingSignIn] = {}
        self._finished: dict[str, FinishedSignIn] = {}
        self._codes: dict[str, RedCheckAuthorizationCode] = {}
        self._token_cache: dict[str, tuple[float, AccessToken | None]] = {}

    # --- Clients ---

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        return self.store.get_client(client_id)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        for uri in client_info.redirect_uris or []:
            if not is_allowed_redirect_uri(str(uri)):
                raise RegistrationError("invalid_redirect_uri",
                                        f"Redirect URIs must use https, or http on localhost: {uri}")
        self.store.save_client(client_info)

    # --- Authorization ---

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        self._prune()
        sign_in = PendingSignIn(
            id=secrets.token_urlsafe(32),
            csrf=secrets.token_urlsafe(32),
            client_id=client.client_id,
            client_name=(client.client_name or "").strip() or DEFAULT_CLIENT_NAME,
            params=params,
            expires_at=self.clock() + SIGN_IN_TTL,
        )
        self._sign_ins[sign_in.id] = sign_in
        return f"{self.public_url}/login?request={sign_in.id}"

    def sign_in(self, request_id: str | None) -> PendingSignIn | None:
        self._prune()
        return self._sign_ins.get(request_id or "")

    def finished(self, request_id: str | None) -> FinishedSignIn | None:
        self._prune()
        return self._finished.get(request_id or "")

    def code_unused(self, finished: FinishedSignIn) -> bool:
        """Whether the code an approved sign-in issued is still waiting to be exchanged."""
        self._prune()
        return finished.code is not None and finished.code in self._codes

    def _finish(self, sign_in: PendingSignIn, *, approved: bool, redirect_url: str, code: str | None) -> str:
        self._sign_ins.pop(sign_in.id, None)
        self._finished[sign_in.id] = FinishedSignIn(
            id=sign_in.id, csrf=sign_in.csrf, client_name=sign_in.client_name, approved=approved,
            redirect_url=redirect_url, code=code, expires_at=self.clock() + CODE_TTL,
        )
        return redirect_url

    @staticmethod
    def csrf_matches(sign_in: PendingSignIn | FinishedSignIn, value: Any) -> bool:
        return isinstance(value, str) and hmac.compare_digest(sign_in.csrf.encode(), value.encode())

    async def login_with_password(self, sign_in: PendingSignIn, identifier: str, password: str) -> None:
        if not identifier.strip() or not password:
            raise SignInError("credentials")
        await self._login(sign_in, "/auth/login", {"emailOrUsername": identifier.strip(), "password": password})

    async def login_with_google(self, sign_in: PendingSignIn, credential: str) -> None:
        if not credential:
            raise SignInError("credentials")
        await self._login(sign_in, "/auth/google", {"idToken": credential})

    async def _login(self, sign_in: PendingSignIn, path: str, body: dict[str, str]) -> None:
        try:
            data = await self.api.post(path, body, token=None)
        except RedCheckError as error:
            # Every 4xx reads the same, whatever the reason (unknown user, wrong password, bad Google token).
            raise SignInError("unavailable" if error.status is None or error.status >= 500 else "credentials")
        jwt = data.get("token") if isinstance(data, dict) else None
        if not jwt:
            raise SignInError("unavailable")
        try:
            profile = await self.api.get("/users/profile", token=jwt)
        except RedCheckError:
            raise SignInError("unavailable") from None
        sign_in.jwt = jwt
        sign_in.username = (profile or {}).get("username") if isinstance(profile, dict) else None

    def approve(self, sign_in: PendingSignIn) -> str:
        """The user allowed access: issue a one-time code and return where to send the browser."""
        assert sign_in.jwt, "approve() needs a signed-in user"
        params = sign_in.params
        code = RedCheckAuthorizationCode(
            code=secrets.token_urlsafe(32),
            scopes=params.scopes or [],
            expires_at=self.clock() + CODE_TTL,
            client_id=sign_in.client_id,
            code_challenge=params.code_challenge,
            redirect_uri=params.redirect_uri,
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
            resource=params.resource,
            subject=sign_in.username,
            jwt=sign_in.jwt,
        )
        self._codes[code.code] = code
        url = construct_redirect_uri(str(params.redirect_uri), code=code.code, state=params.state)
        return self._finish(sign_in, approved=True, redirect_url=url, code=code.code)

    def deny(self, sign_in: PendingSignIn) -> str:
        url = construct_redirect_uri(str(sign_in.params.redirect_uri), error="access_denied",
                                     error_description="The user denied access.", state=sign_in.params.state)
        return self._finish(sign_in, approved=False, redirect_url=url, code=None)

    # --- Tokens ---

    async def load_authorization_code(self, client: OAuthClientInformationFull,
                                      authorization_code: str) -> RedCheckAuthorizationCode | None:
        self._prune()
        code = self._codes.get(authorization_code)
        return code if code and code.client_id == client.client_id else None

    async def exchange_authorization_code(self, client: OAuthClientInformationFull,
                                          authorization_code: RedCheckAuthorizationCode) -> OAuthToken:
        # Single use: whatever happens next, this code is gone.
        if self._codes.pop(authorization_code.code, None) is None:
            raise TokenError("invalid_grant", "authorization code does not exist")
        name = (client.client_name or "").strip()[:100] or DEFAULT_CLIENT_NAME
        try:
            created = await self.api.post("/mcp-tokens", {"name": name}, token=authorization_code.jwt)
            access_token = created["token"]
            expires_at = epoch_of(created["expiresAt"])
        except (RedCheckError, KeyError, TypeError, ValueError):
            raise TokenError("invalid_grant", "The sign-in could not be completed. Sign in again.") from None
        self.store.save_issued_token(access_token, client.client_id, expires_at)
        return OAuthToken(access_token=access_token, token_type="Bearer",
                          expires_in=max(0, expires_at - int(self.clock())))

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> RefreshToken | None:
        return None  # never issued

    async def exchange_refresh_token(self, client: OAuthClientInformationFull, refresh_token: RefreshToken,
                                     scopes: list[str]) -> OAuthToken:
        raise TokenError("invalid_grant", "Refresh tokens are not issued. Sign in again.")

    async def load_access_token(self, token: str) -> AccessToken | None:
        """Checks the token with the backend (GET /mcp-tokens/current), cached for a minute per token."""
        if not token.startswith(MCP_TOKEN_PREFIX):
            return None
        key = token_hash(token)
        now = self.clock()
        cached = self._token_cache.get(key)
        if cached and cached[0] > now:
            return cached[1]
        try:
            current = await self.api.get("/mcp-tokens/current", token=token)
            access = AccessToken(
                token=token,
                client_id=self.store.client_of_token(token) or "",
                scopes=[],
                expires_at=epoch_of(current["expiresAt"]),
                subject=current.get("username"),
            )
        except RedCheckError as error:
            if error.status is None or error.status >= 500:
                return None  # backend down: refuse now, but don't remember it
            access = None
        except (KeyError, TypeError, ValueError):
            access = None
        if len(self._token_cache) >= TOKEN_CACHE_MAX:
            self._token_cache = {k: v for k, v in self._token_cache.items() if v[0] > now}
        self._token_cache[key] = (now + TOKEN_CACHE_TTL, access)
        return access

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        self._token_cache.pop(token_hash(token.token), None)
        try:
            await self.api.delete("/mcp-tokens/current", token=token.token)
        except RedCheckError:
            pass  # already revoked or expired, or the backend is down: nothing more to do here

    # --- Housekeeping ---

    def _prune(self) -> None:
        now = self.clock()
        self._sign_ins = {k: v for k, v in self._sign_ins.items() if v.expires_at > now}
        self._finished = {k: v for k, v in self._finished.items() if v.expires_at > now}
        self._codes = {k: v for k, v in self._codes.items() if v.expires_at > now}
