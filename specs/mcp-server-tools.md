# MCP server with RedCheck tools

## Context

`redcheck-mcp` lets agents (Claude, ChatGPT, Gemini...) use RedCheck by talking, without the web interface. It is a thin MCP server over the RedCheck REST API (`redcheck-backend`): it never touches the database, so ownership checks, demo-account guards and validation stay in the backend.

This is sprint 1 of 2. It builds the server and every tool, authenticated with one backend JWT from configuration so the tools can be tried locally (Claude Desktop, Claude Code, MCP Inspector). Sprint 2 adds OAuth and a dedicated MCP token in the backend; until then the server is not deployed.

The API inventory and decisions behind this spec: `redcheck-backend/specs/api-inventory-for-mcp.md` and the global error handler (`redcheck-backend/specs/error-handler.md`), which returns RFC 9457 `ProblemDetail` errors.

## Requirements

### Project

- Python 3.10+, the official MCP Python SDK (`mcp`, its FastMCP API) and `httpx`. Tests with `pytest`. No other runtime dependencies unless agreed.
- Layout: `src/redcheck_mcp/` (`config.py`, `api.py`, `server.py`, one module per domain under `tools/`), `tests/`, `pyproject.toml`.
- Configuration from environment variables only: `REDCHECK_API_URL`, `REDCHECK_API_TOKEN` (sprint 1 only), `MCP_HOST`, `MCP_PORT`. An `example.env` with placeholders (named so because the harness treats any `.env.*` file as a secret); `.env` is gitignored. No secret, real data or personal path in the repo.
- Runs over Streamable HTTP at `/mcp` by default, and over stdio with `--stdio` for local clients.
- `LICENSE` is AGPLv3, same text as the other RedCheck repos. `README.md` explains what it is, how to run it locally and how to connect Claude Desktop and Claude Code. `CLAUDE.md` holds the conventions for agents working on this repo.

### API client

- One `httpx` client that sends the bearer token and maps errors: a `ProblemDetail` body becomes a tool error with its `detail`, and `fieldErrors` when present; a 401 says the token is missing or expired; a 5xx or network failure says RedCheck is unavailable, without internal details.
- Dates and times: the backend uses local times in `Europe/Madrid` without an offset. Tools accept ISO dates/times with or without an offset; with one, they are converted to `Europe/Madrid`. Every tool description that takes a time says so.

### Tools

Every tool has a clear description written for an agent, typed parameters, and MCP annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`). Results are compact JSON with the subject name next to every `subjectId`.

- Overview and history (read only): `get_overview` (subjects with pending and completed-today tasks), `list_tasks` (date range, optional subject and status), `get_day_history` (one past day, or the available range), `get_progress` (one day, or the heatmap), `list_trash`.
- Tasks: `create_tasks` (one or several at once), `update_task`, `set_task_completed` (complete or reopen), `delete_task` (soft delete, to the trash), `restore_task`. Tools that act on one task take `task_id` and `subject_id`, both returned by every listing, since the API nests tasks under their subject.
- Subjects: `list_subjects`, `create_subject`, `update_subject`, `set_subject_archived`, `delete_subject` (soft), `restore_subject`. Wherever a tool takes a subject, it accepts its id or its name (case-insensitive); an unknown name is an error that lists the existing ones, never an implicit creation.
- Routines: `list_routines`, `create_routine`, `update_routine`, `set_routine_active`, `delete_routine`. Frequency is given in a friendly form (`daily`, `weekly`, `biweekly`, `monthly`, a list of weekdays such as `["mon", "thu"]`, or a day of the month 1-31 or `last`) and translated to the backend format (`0 0 0 * * 1,4`, `MONTHLY:LAST`...).
- Calendar: `list_events` (date range), `create_event`, `update_event`, `delete_event`, `list_event_categories`, `create_event_category`, and for recurring events `list_event_series`, `create_event_series`, `update_event_series`, `set_event_series_active`, `delete_event_series` (same frequency form, plus `yearly`).
- Notes (Markdown): `list_notes` (id, dates, first line, optional text filter applied by the server), `get_note`, `create_note`, `update_note` (mode `replace` or `append`; it takes the `updatedAt` the agent read and refuses if the note changed since), `delete_note` (marked destructive: notes have no trash). The 5000-character limit is in the descriptions and checked before calling the API.
- SmartCheck AI: `run_ai_plan` (starts the analysis and waits up to 60 seconds for it, otherwise says to call `get_ai_plan` later) and `get_ai_plan` (today's plan, or that there is none).
- Not exposed: hard deletes (`/force`), account, password, alias, notifications, feedback, auth and admin endpoints.

### Resources and prompts

- Resources: `redcheck://guide` (how RedCheck works: subjects, tasks, priorities, routines, trash, notes, time zone) and `redcheck://notes/{id}` (`text/markdown`).
- Prompts: `plan_my_day`, `brain_dump` (free text to tasks, confirming before creating), `end_of_day`, `weekly_review`, `note_to_tasks`.

### Tests

- Each tool is tested against a mocked API (`httpx.MockTransport`): the request it sends and how it shapes the result.
- Error mapping, frequency translation, time zone conversion, subject name resolution and the note checks (length, append, changed-since refusal) have their own tests.
- A test lists the server's tools, resources and prompts and checks the names and annotations above.

## Acceptance criteria

| Id | Check | How |
|---|---|---|
| tests-pass | The whole test suite passes | `.venv/bin/python -m pytest` exits 0 |

## Out of scope

- OAuth, the backend MCP token and read-only demo accounts via MCP (sprint 2).
- Deployment: Dockerfile, CI, compose and nginx changes.
- Any change to `redcheck-backend` or `redcheck-frontend`.
