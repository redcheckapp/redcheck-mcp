"""Tasks: create (one or several), edit, complete or reopen, move to the trash and back."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field

from ..api import RedCheckAPI, RedCheckError
from ..times import DATETIME_HINT, to_local_datetime
from .common import SET, WRITE, Subjects, clearable, find_task, task_view

Priority = Literal["LOW", "MEDIUM", "HIGH"]
TaskId = Annotated[int, Field(description="The task's id, from get_overview or list_tasks.")]
SubjectId = Annotated[int, Field(description="The task's subjectId, returned next to its id by every listing.")]


class NewTask(BaseModel):
    subject: str | int = Field(description="Subject name or id. It must exist already.")
    title: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    deadline: str | None = Field(default=None, description=DATETIME_HINT)
    priority: Priority | None = Field(default=None, description="Defaults to MEDIUM.")


def register(mcp: FastMCP, api: RedCheckAPI) -> None:

    @mcp.tool(annotations=WRITE)
    async def create_tasks(
        tasks: Annotated[list[NewTask], Field(min_length=1, description="One or more tasks to create.")],
    ) -> dict[str, Any]:
        """Create one or several tasks at once, e.g. from a list the user dictated.

        Each one goes to an existing subject. Tasks that fail are reported in 'failed' and the rest are still created."""
        subjects = await Subjects.load(api)
        created, failed = [], []
        for index, task in enumerate(tasks):
            try:
                subject = subjects.resolve(task.subject)
                body = {
                    "title": task.title,
                    "description": task.description,
                    "deadline": to_local_datetime(task.deadline) if task.deadline else None,
                    "priority": task.priority,
                }
                created.append(task_view(await api.post(f"/subjects/{subject['id']}/tasks", json=body), subjects))
            except (RedCheckError, ToolError, ValueError) as error:
                failed.append({"index": index, "title": task.title, "error": str(error)})
        if not created:
            raise ToolError("No task was created. " + " ".join(f"'{f['title']}': {f['error']}" for f in failed))
        return {"created": created, "failed": failed}

    @mcp.tool(annotations=WRITE)
    async def update_task(
        task_id: TaskId,
        subject_id: SubjectId,
        title: Annotated[str | None, Field(max_length=100, description="New title.")] = None,
        description: Annotated[str | None, Field(max_length=500, description='New description; "" clears it.')] = None,
        deadline: Annotated[str | None, Field(description=f'New deadline; "" removes it. {DATETIME_HINT}')] = None,
        priority: Annotated[Priority | None, Field(description="New priority.")] = None,
    ) -> dict[str, Any]:
        """Change a task's title, description, deadline or priority. Fields left out keep their value."""
        if title is None and description is None and deadline is None and priority is None:
            raise ToolError("Nothing to change. Give at least one of title, description, deadline or priority.")
        current = await find_task(api, subject_id, task_id)
        new_deadline = clearable(deadline, current.get("deadline"))
        body = {
            "title": title.strip() if title and title.strip() else current.get("title"),
            "description": clearable(description, current.get("description")),
            "deadline": to_local_datetime(new_deadline) if new_deadline else None,
            "priority": priority,  # None keeps the current one on the backend
        }
        updated = await api.put(f"/subjects/{subject_id}/tasks/{task_id}", json=body)
        return {"task": task_view(updated, await Subjects.load(api))}

    @mcp.tool(annotations=SET)
    async def set_task_completed(
        task_id: TaskId,
        subject_id: SubjectId,
        completed: Annotated[bool, Field(description="true marks it done, false reopens it.")],
    ) -> dict[str, Any]:
        """Mark a task as done, or reopen it."""
        updated = await api.patch(f"/subjects/{subject_id}/tasks/{task_id}/complete", json={"completed": completed})
        return {"task": task_view(updated, await Subjects.load(api))}

    @mcp.tool(annotations=SET)
    async def delete_task(task_id: TaskId, subject_id: SubjectId) -> dict[str, Any]:
        """Move a task to the trash. restore_task brings it back; the trash is emptied automatically after a while."""
        await api.delete(f"/subjects/{subject_id}/tasks/{task_id}")
        return {"deleted": True, "taskId": task_id, "message": "Moved to the trash. restore_task brings it back."}

    @mcp.tool(annotations=SET)
    async def restore_task(task_id: TaskId, subject_id: SubjectId) -> dict[str, Any]:
        """Bring a task back from the trash. list_trash shows what is there."""
        restored = await api.patch(f"/subjects/{subject_id}/tasks/{task_id}/restore")
        return {"task": task_view(restored, await Subjects.load(api))}
