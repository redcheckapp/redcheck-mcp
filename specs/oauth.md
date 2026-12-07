# OAuth sign-in

## Context

Sprint 1 built the server with one RedCheck JWT from `REDCHECK_API_TOKEN`. That only works locally for one person. To add RedCheck to Claude.ai, ChatGPT or any remote MCP client, each user has to sign in with their own account. That is the MCP authorization flow: OAuth 2.1 with PKCE, protected resource metadata (RFC 9728) and dynamic client registration (RFC 7591).

This server is its own authorization server: it shows a login and consent page and issues the tokens. The token a client gets is a backend MCP token (`rcm_...`, `redcheck-backend/specs/mcp-tokens.md`). It lasts 90 days (24 hours for demo accounts), the user can revoke it from the web app, and the backend enforces what it can reach and that demo accounts are read-only. There are no refresh tokens: when a token expires or is revoked, the client asks the user to sign in again.

Depends on `redcheck-backend/specs/mcp-tokens.md` being merged.

## Requirements

### Authorization server

- Built on the MCP SDK's auth support (`OAuthAuthorizationServerProvider`, `AuthSettings`), not by hand. It serves `/.well-known/oauth-protected-resource`, `/.well-known/oauth-authorization-server`, `/authorize`, `/token`, `/register` and `/revoke`. PKCE (`S256`) is required.
- Dynamic client registration is open. Registered clients are kept in a SQLite file (stdlib `sqlite3`) under `MCP_DATA_DIR`, so they survive restarts. Redirect URIs must be `https`, or `http` on a loopback host.
- Authorization codes and pending sign-ins live in memory: random, single use, 10 minutes. A restart in the middle of a sign-in just makes that sign-in fail.
- The code holds the user's web JWT, never written to disk. At `/token` the server exchanges it for an MCP token (`POST /mcp-tokens`, named after the client's `client_name`) and drops the JWT. The response is `{access_token, token_type: "Bearer", expires_in}`, with no `refresh_token`.
- `/revoke` calls `DELETE /mcp-tokens/current` with that token.

### Login and consent

- `/authorize` redirects to the server's own `/login` page with the pending sign-in's id.
- `/login`: email or username and password, sent to the backend's `/auth/login`, and a "Sign in with Google" button (Google Identity Services, `GOOGLE_CLIENT_ID`) whose ID token goes to `/auth/google`. Wrong credentials show the same message whatever the reason. Without `GOOGLE_CLIENT_ID` the button is hidden.
- Next comes a consent page that names the client and the host of its redirect URI. It says the client will be able to read and change tasks, subjects, routines, calendar and notes, and for a demo account that access is read-only. Allow redirects with the code; Deny redirects with `error=access_denied`.
- Plain server-rendered HTML in `src/redcheck_mcp/web/`, minimal and in RedCheck's look, in English or Spanish from `Accept-Language`. No JavaScript other than Google's button.
- Forms carry the pending sign-in's id and a CSRF token bound to it. Pages send `Content-Security-Policy` with `frame-ancestors 'none'`, so the consent page can't be framed. Failed logins are limited per IP in memory (10 every 10 minutes).

### Tools with per-user tokens

- Over HTTP, every tool call uses the caller's token. `RedCheckAPI` takes the token per request from the SDK's auth context instead of from configuration. A request without a valid token gets 401 with `WWW-Authenticate` pointing to the resource metadata (the SDK does this).
- The provider checks tokens with `GET /mcp-tokens/current`, cached in memory for 60 seconds per token hash, so a revocation in the web app takes effect within a minute.
- `--stdio` keeps working as today with `REDCHECK_API_TOKEN`. Over HTTP, `REDCHECK_API_TOKEN` is ignored.
- A demo account's write gets the backend's 403 `ProblemDetail`, which `api.py` already turns into a message the agent can show.

### Configuration and docs

- New variables: `MCP_PUBLIC_URL` (the public base URL, used as issuer and resource), `MCP_DATA_DIR`, `GOOGLE_CLIENT_ID` (optional). In `example.env` with placeholders.
- `README.md`: how to connect from Claude.ai and ChatGPT (URL `<MCP_PUBLIC_URL>/mcp`), how to try OAuth locally with the MCP Inspector, and how to revoke access. `CLAUDE.md`: the auth architecture, replacing the "Not here yet" section.

### Tests

Against the ASGI app with `httpx.ASGITransport` and the `FakeAPI` backend:

- Metadata endpoints and registration (accepted and rejected redirect URIs; clients survive a new provider on the same SQLite file).
- The full flow: register, authorize, login, consent, token with a valid PKCE verifier; the token endpoint calls `POST /mcp-tokens` with the JWT.
- Failures: wrong PKCE verifier, reused code, expired code, Deny, wrong password, Google login, missing CSRF token, login rate limit.
- A tool call with the issued token sends exactly that token to the API; without a token it is 401 with `WWW-Authenticate`; a revoked token stops working after the cache expires.
- `/revoke` calls `DELETE /mcp-tokens/current`.
- `--stdio` still uses `REDCHECK_API_TOKEN`.

## Acceptance criteria

| Id | Check | How |
|---|---|---|
| tests-pass | The whole test suite passes | `.venv/bin/python -m pytest` exits 0 |
| oauth-tests | The OAuth tests exist and pass | `.venv/bin/python -m pytest tests/test_oauth.py` exits 0 |

## Out of scope

- Refresh tokens and scopes per token.
- Client ID metadata documents (registration by URL). Dynamic registration is enough for Claude and ChatGPT today.
- Deployment: Dockerfile, CI, compose, nginx (own spec).
- Changes to `redcheck-backend` or `redcheck-frontend`.
