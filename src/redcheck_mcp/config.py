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
        return cls(api_url=api_url, api_token=token, host=env.get("MCP_HOST", "127.0.0.1").strip(), port=port)
