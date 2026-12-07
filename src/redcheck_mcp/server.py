"""Builds the MCP server: every tool, resource and prompt, on top of one API client."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from . import prompts, resources
from .api import RedCheckAPI
from .tools import ai, calendar, notes, overview, routines, subjects, tasks

INSTRUCTIONS = """\
RedCheck is the user's planner: subjects, tasks, routines, calendar events and Markdown notes, plus SmartCheck AI \
for a daily plan. Start with get_overview. All dates and times are local to Europe/Madrid. Tools that act on one \
task need its id and its subjectId, both returned by every listing. Never create a subject the user didn't ask \
for, and confirm before deleting anything. The resource redcheck://guide explains how RedCheck works."""


def create_server(api: RedCheckAPI, *, host: str = "127.0.0.1", port: int = 8000,
                  ai_poll_interval: float = 3.0, ai_timeout: float = 60.0) -> FastMCP:
    mcp = FastMCP("RedCheck", instructions=INSTRUCTIONS, host=host, port=port)
    for module in (overview, tasks, subjects, routines, calendar, notes):
        module.register(mcp, api)
    ai.register(mcp, api, poll_interval=ai_poll_interval, timeout=ai_timeout)
    resources.register(mcp, api)
    prompts.register(mcp)
    return mcp
