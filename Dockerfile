FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Only what the package needs to install: no tests, no dev extras.
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install . && rm -rf /app/src /app/build

# Registered OAuth clients live in /data (a volume, so they survive redeploys).
RUN useradd --system --uid 10001 --home-dir /app redcheck \
    && mkdir /data \
    && chown redcheck /data
USER redcheck
VOLUME ["/data"]

ENV MCP_HOST=0.0.0.0 \
    MCP_PORT=8000 \
    MCP_DATA_DIR=/data

EXPOSE 8000

# Standard library only: the image has no curl.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

CMD ["redcheck-mcp"]
