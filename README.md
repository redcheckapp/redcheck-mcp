# redcheck-mcp

An [MCP](https://modelcontextprotocol.io) server for [RedCheck](https://redcheckapp.com). It lets an agent (Claude, ChatGPT, Gemini or any MCP client) use your RedCheck by talking: see what's pending, create tasks from a list you dictate, plan the day, keep notes, move things around the calendar.

It is a thin layer over the RedCheck API. It never touches the database, so everything the web app enforces (who owns what, validation, demo accounts) applies here too.

> **Status:** over HTTP, every user signs in with their own RedCheck account through OAuth, so anyone can add it to Claude or ChatGPT. Over stdio it still uses one token from its configuration, for local use. Meant to run at `https://mcp.redcheckapp.com` (see [Deploy](#deploy)).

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
| `REDCHECK_API_TOKEN` | stdio only. Your RedCheck token: log in to the web app and copy `token` from the browser's localStorage. It lasts 24 hours. Ignored over HTTP. |
| `MCP_HOST`, `MCP_PORT` | Where the HTTP transport listens (default `127.0.0.1:8000`) |
| `MCP_PUBLIC_URL` | HTTP only, required. The server's public base URL, used as OAuth issuer, e.g. `https://mcp.example.com` or `http://localhost:8000` |
| `MCP_DATA_DIR` | HTTP only. Where registered OAuth clients are kept (a SQLite file). Default `data` |
| `GOOGLE_CLIENT_ID` | Optional. Shows "Sign in with Google" on the login page. The same OAuth client as the web app; add the MCP origin to its authorized JavaScript origins and `<MCP_PUBLIC_URL>/login/google` to its authorized redirect URIs |

```bash
.venv/bin/redcheck-mcp            # Streamable HTTP at http://127.0.0.1:8000/mcp, with OAuth sign-in
.venv/bin/redcheck-mcp --stdio    # for local clients that start the server themselves
```

## Sign-in (OAuth)

Over HTTP the server is its own OAuth 2.1 authorization server, as the MCP spec describes: protected resource metadata, dynamic client registration and PKCE. A client that connects to `<MCP_PUBLIC_URL>/mcp` without a token gets a 401 pointing to the metadata, registers itself and sends the user to the login page. The user signs in with their RedCheck account (password or Google) and allows access. The client then gets a RedCheck MCP token: it lasts 90 days (24 hours for the demo accounts, which are read-only here), and the user can revoke it from RedCheck at any time. There are no refresh tokens: when it expires, the client asks to sign in again.

Behind a reverse proxy, set `FORWARDED_ALLOW_IPS` to the proxy's address so the failed-login limit (10 every 10 minutes) counts each user's IP and not the proxy's.

### Claude.ai and ChatGPT

Add a custom connector with the URL `<MCP_PUBLIC_URL>/mcp`. Both need a public HTTPS URL.

### Try OAuth locally

With the backend on `http://localhost:8080`:

```bash
REDCHECK_API_URL=http://localhost:8080 MCP_PUBLIC_URL=http://localhost:8000 .venv/bin/redcheck-mcp
npx @modelcontextprotocol/inspector
```

In the Inspector, pick "Streamable HTTP", enter `http://localhost:8000/mcp` and use "Open Auth Settings" to run the flow. Claude Code works too: `claude mcp add --transport http redcheck http://localhost:8000/mcp`, then `/mcp` to sign in.

### Claude Code (stdio)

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

### MCP Inspector (stdio)

```bash
npx @modelcontextprotocol/inspector .venv/bin/redcheck-mcp --stdio
```

## Deploy

The `Dockerfile` builds an image that runs the HTTP transport on `0.0.0.0:8000` as a non-root user. It runs next to the backend, behind the NGINX gateway, defined in `redcheck-infrastructure` (service `mcp`).

| Variable | In production |
|---|---|
| `REDCHECK_API_URL` | `http://backend:8080` (the backend on the compose network) |
| `MCP_PUBLIC_URL` | `https://mcp.redcheckapp.com` |
| `GOOGLE_CLIENT_ID` | the web app's client id |
| `FORWARDED_ALLOW_IPS` | `*`: the container is only reachable through the gateway, so `X-Forwarded-For` can be trusted |

- `/data` is a volume holding the registered OAuth clients. Keep it across redeploys, or every connected client has to register and sign in again.
- `GET /health` answers `{"status": "ok"}` without a token or a backend call; the image's `HEALTHCHECK` uses it.
- With `MCP_PUBLIC_URL` set, only its host and localhost are accepted in the `Host` header, even when listening on `0.0.0.0`.

**CI** (`.github/workflows/deploy.yml`): every pull request and push runs the tests. A push to `main` also pushes `<DOCKERHUB_USERNAME>/redcheck-mcp:latest` and runs `docker compose pull mcp && docker compose up -d mcp` on the server over SSH. It needs these repo secrets, the same as the other RedCheck repos: `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`, `SERVER_HOST`, `SERVER_USER`, `SERVER_SSH_KEY`.

**One-time setup:** add the secrets above; in the Google Cloud console, add `https://mcp.redcheckapp.com` to the OAuth client's authorized JavaScript origins and `https://mcp.redcheckapp.com/login/google` to its authorized redirect URIs. The DNS record, certificate and gateway are covered in `redcheck-infrastructure`.

## Tests

```bash
.venv/bin/python -m pytest
```

The tests run against a fake RedCheck API (`httpx.MockTransport`); they need no backend. The OAuth tests drive the whole flow over the ASGI app.

## License

[AGPL-3.0](LICENSE). If you run a modified version as a service, you must publish its source.
