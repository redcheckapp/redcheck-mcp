"""Helpers shared by the tool modules: annotations, result shapes and subject lookups."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from ..api import RedCheckAPI

# MCP's default for a tool that isn't read-only is "destructive", so every write says so explicitly.
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)
SET = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)
DESTRUCTIVE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False)


def compact(data: dict[str, Any]) -> dict[str, Any]:
    """Drop empty values, so results stay short for the agent."""
    return {key: value for key, value in data.items() if value is not None}


def clearable(value: str | None, current: Any) -> Any:
    """Update semantics for optional fields: None keeps the current value, "" clears it."""
    if value is None:
        return current
    return value if value.strip() else None


def task_view(task: dict[str, Any], subjects: Subjects | None = None) -> dict[str, Any]:
    subject_id = task.get("subjectId")
    return compact({
        "id": task.get("id"),
        "subjectId": subject_id,
        "subject": subjects.name(subject_id) if subjects else None,
        "title": task.get("title"),
        "description": task.get("description") or None,
        "priority": task.get("priority"),
        "deadline": task.get("deadline"),
        "completed": task.get("completed"),
        "completedDate": task.get("completedDate"),
        "overdue": task.get("overdue") or None,
    })


def subject_view(subject: dict[str, Any]) -> dict[str, Any]:
    return compact({
        "id": subject.get("id"),
        "name": subject.get("name"),
        "description": subject.get("description") or None,
        "archived": subject.get("archived") or None,
    })


class Subjects:
    """The user's subjects, loaded once per tool call, to name them and resolve references."""

    def __init__(self, items: list[dict[str, Any]]):
        self.items = items
        self._names = {s.get("id"): s.get("name") for s in items}

    @classmethod
    async def load(cls, api: RedCheckAPI, *, deleted: bool = False) -> Subjects:
        items = await api.get("/subjects", params={"deleted": True} if deleted else None)
        return cls(items or [])

    def name(self, subject_id: Any) -> str | None:
        return self._names.get(subject_id)

    def resolve(self, ref: str | int) -> dict[str, Any]:
        """A subject by name (case-insensitive) or id. Never creates one."""
        text = str(ref).strip()
        for subject in self.items:
            if str(subject.get("name", "")).strip().casefold() == text.casefold():
                return subject
        if text.isdigit():
            for subject in self.items:
                if subject.get("id") == int(text):
                    return subject
        names = ", ".join(sorted(str(s.get("name")) for s in self.items)) or "none yet"
        raise ToolError(f"There is no subject '{ref}'. Existing subjects: {names}. Ask the user whether to create it "
                        "with create_subject.")


async def find_task(api: RedCheckAPI, subject_id: int, task_id: int) -> dict[str, Any]:
    """The current state of one task. The API has no GET by id, only the subject's task list."""
    tasks = await api.get(f"/subjects/{subject_id}/tasks") or []
    for task in tasks:
        if task.get("id") == task_id:
            return task
    raise ToolError(f"Task {task_id} was not found in subject {subject_id}. Check both ids with get_overview or "
                    "list_tasks; it may also be in the trash (list_trash).")


def find_by_id(items: list[dict[str, Any]], item_id: int, what: str, hint: str) -> dict[str, Any]:
    for item in items:
        if item.get("id") == item_id:
            return item
    raise ToolError(f"{what} {item_id} was not found. {hint}")
