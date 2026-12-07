# Deployment: image and CI

## Context

`redcheck-mcp` signs users in with OAuth (`specs/oauth.md`), so Claude.ai and ChatGPT can connect to it, but only at a public HTTPS URL. It will run as one more container next to the backend, at `https://mcp.redcheckapp.com`, behind the existing NGINX gateway (`redcheck-infrastructure/specs/mcp-service.md`).

This spec covers this repo's part: a Docker image, a CI workflow that tests, builds, pushes and deploys it like the backend's, and two small server changes the container needs.

## Requirements

### Server changes

- `GET /health` answers `200` with `{"status": "ok"}`, without a token, for the container health check. It doesn't call the backend.
- Host checking stays on in the container: the server listens on `0.0.0.0` there, and today FastMCP's DNS rebinding protection only applies when bound to localhost. With `MCP_PUBLIC_URL` set, the allowed `Host` values are its host plus the localhost ones, whatever `MCP_HOST` is.

### Image

- `Dockerfile` on `python:3.13-slim`: installs the package (no dev extras), runs as a non-root user, and sets `MCP_HOST=0.0.0.0`, `MCP_PORT=8000` and `MCP_DATA_DIR=/data`. `/data` is owned by that user and declared as a volume. It exposes `8000` and runs `redcheck-mcp`.
- `HEALTHCHECK` with the standard library only (no curl in the image): `python -c` fetching `http://127.0.0.1:8000/health`.
- `.dockerignore` keeps `.venv`, `.git`, `tests`, `data`, `.env` and caches out of the build context.

### CI

- `.github/workflows/deploy.yml`, modelled on `redcheck-backend`'s:
  - On pull requests and pushes to `main`: set up Python 3.13, install with `.[dev]`, run `pytest`.
  - On pushes to `main` (and `workflow_dispatch`) after the tests: log in to Docker Hub and push `${{ secrets.DOCKERHUB_USERNAME }}/redcheck-mcp:latest`. Then SSH to the server and run `cd redcheck-app && sudo docker compose pull mcp && sudo docker compose up -d mcp`.
- It uses the same secrets as the other repos (`DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`, `SERVER_HOST`, `SERVER_USER`, `SERVER_SSH_KEY`). They have to be added to this repo by hand; the README says so.

### Docs

- `README.md`: a "Deploy" section covering the image, its variables (`REDCHECK_API_URL`, `MCP_PUBLIC_URL`, `GOOGLE_CLIENT_ID`, `FORWARDED_ALLOW_IPS`), the `/data` volume, the health check, the secrets CI needs and the one-time steps (Google console origin and redirect URI). It also says `example.env` gets the new settings.
- `example.env` gets `MCP_PUBLIC_URL`, `MCP_DATA_DIR` and `GOOGLE_CLIENT_ID` with placeholders (left over from the OAuth sprint).
- `CLAUDE.md`: a short note on the image and CI.

### Tests

- `/health` answers 200 without a token and makes no backend call.
- With `MCP_HOST=0.0.0.0` and a public URL, a request whose `Host` is the public host is accepted and one with any other host is refused.

## Acceptance criteria

| Id | Check | How |
|---|---|---|
| tests-pass | The whole test suite passes | `.venv/bin/python -m pytest` exits 0 |
| image-builds | The image builds | `docker build -t redcheck-mcp:test .` exits 0 |

## Out of scope

- The compose service, NGINX, DNS and certificates: `redcheck-infrastructure/specs/mcp-service.md`.
- Setting `VITE_MCP_URL` in the frontend's build.
- Image tags other than `latest`, multi-arch builds.
