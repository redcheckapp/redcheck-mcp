# CLAUDE.md

Guidance for agents working on `redcheck-mcp`, the MCP server for RedCheck. See `README.md` for what it does and how to run it.

## How we work here

- Everything in the repo is in English: code, comments, docs, commit messages (`type: what changed`).
- **Public repo** (AGPLv3): no secrets, real user data or personal paths. Configuration only through environment variables; `.env` is gitignored, `example.env` has placeholders. GitHub secret scanning and push protection are on.
- Runtime dependencies are only `mcp` and `httpx`. Add one only when agreed.
- Tests: `.venv/bin/python -m pytest`. Every tool is tested against `tests/conftest.py`'s `FakeAPI` (an `httpx.MockTransport`): assert the request it sends and the shape it returns. No test needs a running backend.
- Work is planned as specs in `specs/` (governed by `redcheck-harness`).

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

## Not here yet (sprint 2)

OAuth (the server as authorization server, with login and consent), a dedicated revocable MCP token issued by the backend, and read-only access for the demo accounts. Until then the server runs with one token from `REDCHECK_API_TOKEN` and is not deployed.
