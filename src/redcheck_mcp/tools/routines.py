"""Routines: recurring tasks. RedCheck creates each occurrence as a normal task on its day."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field

from ..api import RedCheckAPI
from ..frequency import build_frequency, describe_frequency
from ..times import DATE_HINT, TIME_HINT, to_local_date, to_local_time
from .common import DESTRUCTIVE, READ, SET, WRITE, Subjects, clearable, compact, find_by_id

RoutineId = Annotated[int, Field(description="The routine's id, from list_routines.")]
Frequency = Annotated[Literal["daily", "weekly", "biweekly", "monthly"] | None,
                      Field(description="A simple repetition. Use this, weekdays or day_of_month, not several.")]
Weekdays = Annotated[list[str] | None,
                     Field(description='Days of the week it repeats on, e.g. ["mon", "thu"].')]
DayOfMonth = Annotated[int | Literal["last"] | None,
                       Field(description='Day of the month it repeats on: 1-31, or "last".')]
NOT_FOUND_HINT = "list_routines shows every routine with its id."


def routine_view(routine: dict[str, Any], subjects: Subjects) -> dict[str, Any]:
    return compact({
        "id": routine.get("id"),
        "subjectId": routine.get("subjectId"),
        "subject": subjects.name(routine.get("subjectId")),
        "title": routine.get("title"),
        "description": routine.get("description") or None,
        "repeats": describe_frequency(routine.get("frequency")),
        "time": routine.get("time"),
        "endDate": routine.get("endDate"),
        "active": routine.get("active"),
        "nextOccurrence": routine.get("nextOccurrence"),
        "currentStreak": routine.get("currentStreak"),
        "longestStreak": routine.get("longestStreak"),
        "completionRate": routine.get("completionRate"),
    })


def _time(value: str | None) -> str | None:
    return to_local_time(value) if value else None


def _date(value: str | None) -> str | None:
    return to_local_date(value) if value else None


def register(mcp: FastMCP, api: RedCheckAPI) -> None:

    async def find_routine(routine_id: int) -> dict[str, Any]:
        return find_by_id(await api.get("/recurring-tasks") or [], routine_id, "Routine", NOT_FOUND_HINT)

    @mcp.tool(annotations=READ)
    async def list_routines(
        active: Annotated[bool | None, Field(description="Only active (true) or paused (false) routines.")] = None,
        subject: Annotated[str | int | None, Field(description="Only this subject, by name or id.")] = None,
    ) -> dict[str, Any]:
        """The user's routines, with how they repeat, the next occurrence and their streaks."""
        routines = await api.get("/recurring-tasks", params={"active": active}) or []
        subjects = await Subjects.load(api)
        if subject is not None:
            subject_id = subjects.resolve(subject)["id"]
            routines = [r for r in routines if r.get("subjectId") == subject_id]
        return {"routines": [routine_view(r, subjects) for r in routines]}

    @mcp.tool(annotations=WRITE)
    async def create_routine(
        subject: Annotated[str | int, Field(description="Subject name or id. It must exist already.")],
        title: Annotated[str, Field(min_length=1, max_length=100)],
        frequency: Frequency = None,
        weekdays: Weekdays = None,
        day_of_month: DayOfMonth = None,
        description: Annotated[str | None, Field(max_length=500)] = None,
        time: Annotated[str | None, Field(description=f"Each task's deadline time. {TIME_HINT}")] = None,
        end_date: Annotated[str | None, Field(description=f"Last day it may repeat. {DATE_HINT}")] = None,
    ) -> dict[str, Any]:
        """Create a routine: a task that repeats. Give exactly one of frequency, weekdays or day_of_month."""
        subjects = await Subjects.load(api)
        current = subjects.resolve(subject)
        body = {
            "title": title,
            "description": description,
            "frequency": build_frequency(frequency, weekdays, day_of_month),
            "time": _time(time),
            "endDate": _date(end_date),
            "subjectId": current["id"],
        }
        created = await api.post(f"/subjects/{current['id']}/recurring-tasks", json=body)
        return {"routine": routine_view(created, subjects)}

    @mcp.tool(annotations=SET)
    async def update_routine(
        routine_id: RoutineId,
        title: Annotated[str | None, Field(max_length=100)] = None,
        description: Annotated[str | None, Field(max_length=500, description='"" clears it.')] = None,
        frequency: Frequency = None,
        weekdays: Weekdays = None,
        day_of_month: DayOfMonth = None,
        time: Annotated[str | None, Field(description=f'"" removes it. {TIME_HINT}')] = None,
        end_date: Annotated[str | None, Field(description=f'"" removes it. {DATE_HINT}')] = None,
    ) -> dict[str, Any]:
        """Change a routine. Fields left out keep their value; give a new frequency, weekdays or day_of_month to change how it repeats."""
        current = await find_routine(routine_id)
        repeats = any(v not in (None, []) for v in (frequency, weekdays, day_of_month))
        if not repeats and all(v is None for v in (title, description, time, end_date)):
            raise ToolError("Nothing to change.")
        body = {
            "title": title.strip() if title and title.strip() else current.get("title"),
            "description": clearable(description, current.get("description")),
            "frequency": build_frequency(frequency, weekdays, day_of_month) if repeats else current.get("frequency"),
            "time": _time(clearable(time, current.get("time"))),
            "endDate": _date(clearable(end_date, current.get("endDate"))),
            "subjectId": current.get("subjectId"),
        }
        updated = await api.put(f"/subjects/{current['subjectId']}/recurring-tasks/{routine_id}", json=body)
        return {"routine": routine_view(updated, await Subjects.load(api))}

    @mcp.tool(annotations=SET)
    async def set_routine_active(
        routine_id: RoutineId,
        active: Annotated[bool, Field(description="false pauses it, true resumes it.")],
    ) -> dict[str, Any]:
        """Pause a routine (no new tasks are created) or resume it."""
        current = await find_routine(routine_id)
        updated = await api.patch(f"/subjects/{current['subjectId']}/recurring-tasks/{routine_id}/active",
                                  json={"active": active})
        return {"routine": routine_view(updated, await Subjects.load(api))}

    @mcp.tool(annotations=DESTRUCTIVE)
    async def delete_routine(routine_id: RoutineId) -> dict[str, Any]:
        """Delete a routine for good. Tasks it already created stay. To stop it for a while, use set_routine_active."""
        current = await find_routine(routine_id)
        await api.delete(f"/subjects/{current['subjectId']}/recurring-tasks/{routine_id}")
        return {"deleted": True, "routineId": routine_id, "title": current.get("title")}
