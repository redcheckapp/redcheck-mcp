"""Entry point: `redcheck-mcp` (Streamable HTTP at /mcp) or `redcheck-mcp --stdio`."""

from __future__ import annotations

import argparse
import sys

from .api import RedCheckAPI
from .auth.context import current_access_token
from .auth.provider import RedCheckOAuthProvider
from .auth.store import AuthStore
from .config import Config, ConfigError
from .server import create_server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="redcheck-mcp", description="MCP server for RedCheck.")
    parser.add_argument("--stdio", action="store_true", help="talk over stdin/stdout instead of HTTP")
    args = parser.parse_args(argv)
    try:
        config = Config.from_env()
    except ConfigError as error:
        print(f"redcheck-mcp: {error}", file=sys.stderr)
        return 2
    if args.stdio:
        # Local and single-user: the token from REDCHECK_API_TOKEN.
        server = create_server(RedCheckAPI(config.api_url, config.api_token), host=config.host, port=config.port)
        server.run(transport="stdio")
        return 0
    # Over HTTP every user signs in with OAuth and each call uses the caller's token; REDCHECK_API_TOKEN is ignored.
    try:
        public_url = config.require_public_url()
    except ConfigError as error:
        print(f"redcheck-mcp: {error}", file=sys.stderr)
        return 2
    api = RedCheckAPI(config.api_url, current_access_token)
    provider = RedCheckOAuthProvider(api, AuthStore(config.data_dir), public_url)
    server = create_server(api, host=config.host, port=config.port, oauth=provider,
                           google_client_id=config.google_client_id)
    server.run(transport="streamable-http")
    return 0


if __name__ == "__main__":
    sys.exit(main())
