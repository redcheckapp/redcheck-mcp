"""Subjects: the groups tasks and routines belong to (a course, a project, an area of life)."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field

from ..api import RedCheckAPI
from .common import READ, SET, WRITE, Subjects, clearable, subject_view

SubjectRef = Annotated[str | int, Field(description="Subject name (case-insensitive) or id.")]


def register(mcp: FastMCP, api: RedCheckAPI) -> None:

    @mcp.tool(annotations=READ)
    async def list_subjects(
        include_archived: Annotated[bool, Field(description="Include archived subjects.")] = True,
    ) -> dict[str, Any]:
        """The user's subjects. Tasks and routines always belong to one."""
        subjects = await Subjects.load(api)
        items = [s for s in subjects.items if include_archived or not s.get("archived")]
        return {"subjects": [subject_view(s) for s in items]}

    @mcp.tool(annotations=WRITE)
    async def create_subject(
        name: Annotated[str, Field(min_length=1, max_length=100)],
        description: Annotated[str | None, Field(max_length=500)] = None,
    ) -> dict[str, Any]:
        """Create a subject. Only do it when the user asked for it or agreed to it."""
        created = await api.post("/subjects", json={"name": name.strip(), "description": description})
        return {"subject": subject_view(created)}

    @mcp.tool(annotations=SET)
    async def update_subject(
        subject: SubjectRef,
        name: Annotated[str | None, Field(max_length=100, description="New name.")] = None,
        description: Annotated[str | None, Field(max_length=500, description='New description; "" clears it.')] = None,
    ) -> dict[str, Any]:
        """Rename a subject or change its description."""
        if name is None and description is None:
            raise ToolError("Nothing to change: give a new name or description.")
        current = (await Subjects.load(api)).resolve(subject)
        body = {
            "name": name.strip() if name and name.strip() else current.get("name"),
            "description": clearable(description, current.get("description")),
        }
        return {"subject": subject_view(await api.put(f"/subjects/{current['id']}", json=body))}

    @mcp.tool(annotations=SET)
    async def set_subject_archived(
        subject: SubjectRef,
        archived: Annotated[bool, Field(description="true archives it, false brings it back.")],
    ) -> dict[str, Any]:
        """Archive a subject the user is done with (it stays, out of the way), or unarchive it."""
        current = (await Subjects.load(api)).resolve(subject)
        updated = await api.patch(f"/subjects/{current['id']}/archive", json={"archived": archived})
        return {"subject": subject_view(updated)}

    @mcp.tool(annotations=SET)
    async def delete_subject(subject: SubjectRef) -> dict[str, Any]:
        """Move a subject to the trash. restore_subject brings it back."""
        current = (await Subjects.load(api)).resolve(subject)
        await api.delete(f"/subjects/{current['id']}")
        return {"deleted": True, "subjectId": current["id"], "name": current.get("name"),
                "message": "Moved to the trash. restore_subject brings it back."}

    @mcp.tool(annotations=SET)
    async def restore_subject(
        subject: Annotated[str | int, Field(description="Name or id of a subject in the trash.")],
    ) -> dict[str, Any]:
        """Bring a subject back from the trash."""
        current = (await Subjects.load(api, deleted=True)).resolve(subject)
        return {"subject": subject_view(await api.patch(f"/subjects/{current['id']}/restore"))}
