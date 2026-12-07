"""SmartCheck AI: RedCheck's own daily plan, built from the user's pending tasks and history."""

from __future__ import annotations

import asyncio
import time
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..api import RedCheckAPI, RedCheckError
from .common import READ, WRITE


async def fetch_plan(api: RedCheckAPI) -> Any | None:
    try:
        return await api.get("/ai/today/analysis")
    except RedCheckError as error:
        if error.status == 404:
            return None
        raise


def register(mcp: FastMCP, api: RedCheckAPI, *, poll_interval: float = 3.0, timeout: float = 60.0) -> None:

    @mcp.tool(annotations=WRITE)
    async def run_ai_plan(
        lang: Annotated[Literal["es", "en"], Field(description="Language of the plan's texts.")] = "es",
    ) -> dict[str, Any]:
        """Ask SmartCheck AI for today's plan: the order to do pending tasks in, a risk level and the reasoning.

        It replaces today's previous plan and takes a while; this waits up to a minute for it. It needs at least one pending task."""
        await api.post("/ai/analyze", params={"lang": lang})
        deadline = time.monotonic() + timeout
        while True:
            plan = await fetch_plan(api)
            if plan is not None:
                return {"status": "ready", "plan": plan}
            if time.monotonic() >= deadline:
                return {"status": "running",
                        "message": "The plan is still being prepared. Call get_ai_plan in a minute."}
            await asyncio.sleep(poll_interval)

    @mcp.tool(annotations=READ)
    async def get_ai_plan() -> dict[str, Any]:
        """Today's SmartCheck AI plan, if there is one."""
        plan = await fetch_plan(api)
        if plan is None:
            return {"status": "none", "message": "There is no plan for today yet. run_ai_plan creates one."}
        return {"status": "ready", "plan": plan}
