"""Configuration, read from environment variables only."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    api_url: str
    api_token: str | None
    host: str
    port: int
    # Over HTTP: the public base URL (OAuth issuer and resource), where to keep registered clients, and the
    # Google client id for "Sign in with Google" (optional).
    public_url: str | None = None
    data_dir: str = "data"
    google_client_id: str | None = None

    def require_public_url(self) -> str:
        if not self.public_url:
            raise ConfigError("MCP_PUBLIC_URL is not set. Over HTTP the server signs users in with OAuth and needs "
                              "its public base URL, e.g. https://mcp.example.com or http://localhost:8000.")
        return self.public_url

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Config:
        env = os.environ if env is None else env
        api_url = env.get("REDCHECK_API_URL", "").strip().rstrip("/")
        if not api_url:
            raise ConfigError("REDCHECK_API_URL is not set. Point it at the RedCheck API, e.g. http://localhost:8080.")
        port_text = env.get("MCP_PORT", "8000").strip()
        try:
            port = int(port_text)
        except ValueError:
            raise ConfigError(f"MCP_PORT must be a number, not '{port_text}'.") from None
        token = env.get("REDCHECK_API_TOKEN", "").strip() or None
        return cls(
            api_url=api_url,
            api_token=token,
            host=env.get("MCP_HOST", "127.0.0.1").strip(),
            port=port,
            public_url=env.get("MCP_PUBLIC_URL", "").strip().rstrip("/") or None,
            data_dir=env.get("MCP_DATA_DIR", "").strip() or "data",
            google_client_id=env.get("GOOGLE_CLIENT_ID", "").strip() or None,
        )
