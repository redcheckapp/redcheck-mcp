"""Entry point: `redcheck-mcp` (Streamable HTTP at /mcp) or `redcheck-mcp --stdio`."""

from __future__ import annotations

import argparse
import sys

from .api import RedCheckAPI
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
    api = RedCheckAPI(config.api_url, config.api_token)
    server = create_server(api, host=config.host, port=config.port)
    server.run(transport="stdio" if args.stdio else "streamable-http")
    return 0


if __name__ == "__main__":
    sys.exit(main())
