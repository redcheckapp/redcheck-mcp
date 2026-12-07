# redcheck-mcp

An [MCP](https://modelcontextprotocol.io) server for [RedCheck](https://redcheckapp.com). It lets an agent (Claude, ChatGPT, Gemini or any MCP client) use your RedCheck by talking: see what's pending, create tasks from a list you dictate, plan the day, keep notes, move things around the calendar.

It is a thin layer over the RedCheck API. It never touches the database, so everything the web app enforces (who owns what, validation, demo accounts) applies here too.

> **Status:** sprint 1 of 2. The server authenticates with one RedCheck token from its configuration, which is enough to try it locally. Sign-in with OAuth, so anyone can add it to Claude or ChatGPT with their own account, comes in sprint 2.

## What it offers

**Tools**

| Area | Tools |
|---|---|
| Overview | `get_overview`, `list_tasks`, `get_day_history`, `get_progress`, `list_trash` |
| Tasks | `create_tasks` (one or several), `update_task`, `set_task_completed`, `delete_task`, `restore_task` |
| Subjects | `list_subjects`, `create_subject`, `update_subject`, `set_subject_archived`, `delete_subject`, `restore_subject` |
| Routines | `list_routines`, `create_routine`, `update_routine`, `set_routine_active`, `delete_routine` |
| Calendar | `list_events`, `create_event`, `update_event`, `delete_event`, `list_event_categories`, `create_event_category`, `list_event_series`, `create_event_series`, `update_event_series`, `set_event_series_active`, `delete_event_series` |
| Notes (Markdown) | `list_notes`, `get_note`, `create_note`, `update_note`, `delete_note` |
| SmartCheck AI | `run_ai_plan`, `get_ai_plan` |

Every tool carries MCP annotations (read-only, destructive, idempotent), so clients can ask before deleting. Deleting tasks and subjects moves them to the trash; deleting notes, routines and events is permanent.

**Resources:** `redcheck://guide` (how RedCheck works) and `redcheck://notes/{id}`.

**Prompts:** `plan_my_day`, `brain_dump`, `end_of_day`, `weekly_review`, `note_to_tasks`.

All dates and times are local to Europe/Madrid, as in RedCheck. A time with an offset (`Z`, `+01:00`) is converted.

## Run it locally

Requires Python 3.10+.

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Configuration comes from environment variables (see `example.env`):

| Variable | Meaning |
|---|---|
| `REDCHECK_API_URL` | The RedCheck API, e.g. `http://localhost:8080` |
| `REDCHECK_API_TOKEN` | Your RedCheck token. Log in to the web app and copy `token` from the browser's localStorage. It lasts 24 hours. |
| `MCP_HOST`, `MCP_PORT` | Where the HTTP transport listens (default `127.0.0.1:8000`) |

```bash
.venv/bin/redcheck-mcp            # Streamable HTTP at http://127.0.0.1:8000/mcp
.venv/bin/redcheck-mcp --stdio    # for clients that start the server themselves
```

### Claude Code

```bash
claude mcp add redcheck --env REDCHECK_API_URL=http://localhost:8080 --env REDCHECK_API_TOKEN=<token> -- /path/to/redcheck-mcp/.venv/bin/redcheck-mcp --stdio
```

### Claude Desktop

In `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "redcheck": {
      "command": "/path/to/redcheck-mcp/.venv/bin/redcheck-mcp",
      "args": ["--stdio"],
      "env": {
        "REDCHECK_API_URL": "http://localhost:8080",
        "REDCHECK_API_TOKEN": "<token>"
      }
    }
  }
}
```

### MCP Inspector

```bash
npx @modelcontextprotocol/inspector .venv/bin/redcheck-mcp --stdio
```

## Tests

```bash
.venv/bin/python -m pytest
```

The tests run against a fake RedCheck API (`httpx.MockTransport`); they need no backend.

## License

[AGPL-3.0](LICENSE). If you run a modified version as a service, you must publish its source.
