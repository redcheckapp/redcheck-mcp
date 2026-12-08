# CLAUDE.md

Guidance for agents working on `redcheck-mcp`, the MCP server for RedCheck. See `README.md` for what it does and how to run it.

## How we work here

- Everything in the repo is in English: code, comments, docs, commit messages (`type: what changed`).
- **Public repo** (AGPLv3): no secrets, real user data or personal paths. Configuration only through environment variables; `.env` is gitignored, `example.env` has placeholders. GitHub secret scanning and push protection are on.
- Runtime dependencies are only `mcp` and `httpx`. Add one only when agreed.
- Tests: `.venv/bin/python -m pytest`. Every tool is tested against `tests/conftest.py`'s `FakeAPI` (an `httpx.MockTransport`): assert the request it sends and the shape it returns. No test needs a running backend.
- Work is planned as specs in `specs/` (governed by `redcheck-harness`).
- Copy style (spec `specs/copy-purge.md`) means no long dashes, angle quotes or arrows in any string, few colons in messages and page texts, and page texts of 160 characters at most; `tests/test_copy_style.py` checks the characters and the length.

## Architecture

- `api.py`: the only place that talks HTTP. It maps errors to messages an agent can act on: the backend's RFC 9457 `ProblemDetail` `detail` (plus `fieldErrors`), a fixed message for 401, and "unavailable" for 5xx and network errors, **never** a 5xx body (it may hold internals).
- `server.py` builds the FastMCP server from one `RedCheckAPI`; `tools/` has one module per domain, each with `register(mcp, api)`. `resources.py` and `prompts.py` likewise.
- The server is a thin layer over `redcheck-backend`'s REST API and never touches the database: ownership, validation and demo-account rules stay in the backend. Don't reimplement them here, except checks that give the agent a better message before a doomed call (note length).
- **Time zone:** the backend uses local `Europe/Madrid` times with no offset. `times.py` converts anything with an offset; every time parameter's description says Europe/Madrid (a test checks it).
- **Frequencies:** `frequency.py` is the one place that knows the backend's shapes (`DAILY`..., `0 0 0 * * 1,4` with Sunday=0, `MONTHLY:<1-31|LAST>`, `YEARLY` for event series only). Keep it in step with the backend's `FrequencyUtils` and the DTOs' `@Pattern`.
- **Updates merge.** The backend's `PUT`s replace whole objects, so `update_*` tools read the current object, apply only the fields given, and send it back. `None` keeps a field, `""` clears an optional one. `update_event` is the exception: the API has no way to read one event by id, so it takes the full event.
- **Tasks need `subject_id`.** Tasks are nested under subjects in the API (`/subjects/{id}/tasks/{taskId}`) and there is no lookup by task id, so task tools take both ids. Every listing returns them together.
- **Subjects by name.** Tools accept a subject name (case-insensitive) or id via `Subjects.resolve`. An unknown name is an error listing the existing ones; never create a subject implicitly.
- **Annotations:** MCP treats a non-read-only tool as destructive unless told otherwise, so every tool sets all hints (`tools/common.py`). Permanent deletes (notes, routines, events, series) are `destructiveHint`; trash moves are not. `tests/test_server.py` pins the full list.
- **Notes:** no GET by id and no versioning in the API. `update_note` requires the `updatedAt` the agent read and refuses if it changed, so a user's edit in the web app isn't overwritten. `append` is read + write on our side.
- **SmartCheck AI:** `POST /ai/analyze` runs in the background; `run_ai_plan` polls `GET /ai/today/analysis` (404 until ready) for up to 60 s.

## Auth (spec `specs/oauth.md`)

- **Two modes.** `--stdio`: one fixed token from `REDCHECK_API_TOKEN`, local only. HTTP: OAuth, and `RedCheckAPI` gets its token per request from `auth/context.py` (`current_access_token`: the SDK's auth context var, or the session's `request_ctx` request, since tools run in the session's task). `REDCHECK_API_TOKEN` is ignored over HTTP. A call can pass its own `token=` (the sign-in flow does; `token=None` sends none).
- **The server is its own authorization server**, built on the SDK (`OAuthAuthorizationServerProvider`): `auth/provider.py`. The tokens it issues are the backend's MCP tokens (`rcm_...`, `redcheck-backend/specs/mcp-tokens.md`), so expiry, revocation, what a token can reach and the demo accounts' read-only rule all live in the backend. Don't add a token format of our own.
- **Flow:** `/authorize` opens a pending sign-in (memory, 10 min) and redirects to `/login` → backend `/auth/login` or `/auth/google` → web JWT kept on the pending sign-in → `/consent` → one-time code (memory, 10 min) holding the JWT → `/token` calls `POST /mcp-tokens` with the JWT and returns that token. The JWT is never written anywhere. No refresh tokens.
- **Storage:** `auth/store.py`, SQLite under `MCP_DATA_DIR`: registered clients (the SDK generates `client_id`, so they must persist) and token hash → client id (the SDK's `/revoke` only revokes a token of the client asking). Never a plain token.
- **Checking tokens:** `load_access_token` calls `GET /mcp-tokens/current`, cached 60 s per token hash (a revocation takes up to a minute). Non-`rcm_` tokens never reach the backend. A backend error (5xx/network) refuses the request but isn't cached.
- **Pages:** `web/pages.py` (HTML, every value escaped, en/es from `Accept-Language`) and `web/routes.py`. Forms carry the sign-in id and a CSRF token; Google's redirect mode posts to `/login/google` with its own `g_csrf_token` double-submit check, and our sign-in id travels in the `rc_signin` cookie (`SameSite=None; Secure`). Pages send a CSP with `frame-ancestors 'none'`, and no `form-action` (Chrome applies it to the redirect back to the client). Failed logins: 10 per IP every 10 minutes, in memory.
- **Resubmitted forms** (spec `specs/sign-in-resubmit.md`): an approved or denied sign-in is kept for 10 minutes as a `FinishedSignIn` (id, CSRF, redirect URL, code; never the JWT). Another `/consent` for it redirects to the same URL while the code is unused (the browser may have dropped the first redirect on a double click), and shows the "done" page once it was exchanged. A repeated login goes to `/consent` without signing in again.
- **Redirect URIs:** `https`, or `http` on a loopback host. Custom schemes are refused.
- **DNS rebinding:** FastMCP only checks `Host` when bound to localhost. `server.transport_security` keeps the check on whenever `MCP_PUBLIC_URL` is set (the container binds `0.0.0.0`) and adds that URL's host to the localhost ones.
- **SDK quirk:** `/revoke` requires a `client_secret` form field, even empty, for public clients.

## Deploy (spec `specs/deployment.md`)

- `Dockerfile`: `python:3.13-slim`, non-root, `MCP_HOST=0.0.0.0`, `MCP_DATA_DIR=/data` (a volume). Its `HEALTHCHECK` calls `GET /health` with the standard library (no curl in the image). `/health` must never call the backend: a backend outage shouldn't restart this container.
- `.github/workflows/deploy.yml` mirrors `redcheck-backend`'s: tests on every PR and push; on `main`, push `redcheck-mcp:latest` to Docker Hub and restart the `mcp` service on the server over SSH. The compose service and NGINX live in `redcheck-infrastructure`.
- Tests: `tests/test_deploy.py`.
