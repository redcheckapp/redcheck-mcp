"""Read-only views: what's on the user's plate, past days, progress and the trash."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from ..api import RedCheckAPI, RedCheckError
from ..times import DATE_HINT, to_local_date, today
from .common import READ, Subjects, subject_view, task_view


def register(mcp: FastMCP, api: RedCheckAPI) -> None:

    @mcp.tool(annotations=READ)
    async def get_overview() -> dict[str, Any]:
        """Start here. Every subject with its pending tasks and the ones completed today, plus today's date.

        Tasks without a deadline only show up here, not in list_tasks."""
        subjects = await api.get("/subjects/with-tasks") or []
        views = []
        pending = 0
        for subject in subjects:
            tasks = [task_view(t) for t in subject.get("tasks") or []]
            pending += sum(1 for t in tasks if not t.get("completed"))
            views.append({**subject_view(subject), "tasks": tasks})
        return {"today": today().isoformat(), "pendingTasks": pending, "subjects": views}

    @mcp.tool(annotations=READ)
    async def list_tasks(
        from_date: Annotated[str, Field(description=f"First day, inclusive. {DATE_HINT}")],
        to_date: Annotated[str, Field(description=f"Last day, inclusive. {DATE_HINT}")],
        subject: Annotated[str | int | None, Field(description="Only this subject, by name or id.")] = None,
        status: Annotated[Literal["all", "pending", "completed", "overdue"],
                          Field(description="Filter by status.")] = "all",
    ) -> dict[str, Any]:
        """Tasks whose deadline falls in a date range, pending or completed, across every subject.

        Use it for the calendar, a week's plan or what was done on past days."""
        start, end = to_local_date(from_date), to_local_date(to_date)
        tasks = await api.get("/tasks", params={"from": start, "to": end}) or []
        subjects = await Subjects.load(api)
        if subject is not None:
            subject_id = subjects.resolve(subject)["id"]
            tasks = [t for t in tasks if t.get("subjectId") == subject_id]
        if status == "pending":
            tasks = [t for t in tasks if not t.get("completed")]
        elif status == "completed":
            tasks = [t for t in tasks if t.get("completed")]
        elif status == "overdue":
            tasks = [t for t in tasks if t.get("overdue")]
        return {"from": start, "to": end, "count": len(tasks), "tasks": [task_view(t, subjects) for t in tasks]}

    @mcp.tool(annotations=READ)
    async def get_day_history(
        date: Annotated[str | None, Field(description=f"The past day to show. Omit it to get the range of days "
                                                       f"that have a record. {DATE_HINT}")] = None,
    ) -> dict[str, Any]:
        """How the user's task list ended on a past day: a fixed record taken at midnight, which later edits don't change."""
        if date is None:
            return await api.get("/tasks/history") or {}
        day = to_local_date(date)
        try:
            return await api.get(f"/tasks/history/{day}")
        except RedCheckError as error:
            if error.status == 404:
                return {"date": day, "found": False,
                        "message": "There is no record for that day. Records start with the user's first task and "
                                   "today has none until midnight."}
            raise

    @mcp.tool(annotations=READ)
    async def get_progress(
        date: Annotated[str | None, Field(description=f"One day. Omit it to get every recorded day. {DATE_HINT}")] = None,
    ) -> dict[str, Any]:
        """Completion stats: tasks completed out of the total, per day."""
        if date is not None:
            return await api.get("/progress/day", params={"date": to_local_date(date)}) or {}
        return {"days": await api.get("/progress/heatmap") or []}

    @mcp.tool(annotations=READ)
    async def list_trash() -> dict[str, Any]:
        """Subjects and tasks in the trash. restore_subject and restore_task bring them back."""
        active = await Subjects.load(api)
        deleted = await Subjects.load(api, deleted=True)
        names = Subjects(active.items + deleted.items)
        tasks: list[dict[str, Any]] = []
        for subject in names.items:
            tasks += await api.get(f"/subjects/{subject['id']}/tasks", params={"deleted": True}) or []
        return {"subjects": [subject_view(s) for s in deleted.items], "tasks": [task_view(t, names) for t in tasks]}
