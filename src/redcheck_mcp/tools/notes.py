"""Notes: free Markdown text. The web app renders it, checklists included."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field

from ..api import RedCheckAPI
from ..times import same_moment
from .common import DESTRUCTIVE, READ, SET, WRITE, find_by_id

MAX_LENGTH = 5000
NoteId = Annotated[int, Field(description="The note's id, from list_notes.")]
MARKDOWN_PREFIX = re.compile(r"^\s*(#{1,6}\s+|[-*+]\s+(\[[ xX]\]\s+)?|\d+[.)]\s+|>\s*)")
NOT_FOUND_HINT = "list_notes shows every note with its id."


def first_line(content: str, limit: int = 80) -> str:
    for line in content.splitlines():
        text = MARKDOWN_PREFIX.sub("", line).strip()
        if text:
            return text if len(text) <= limit else text[: limit - 1] + "…"
    return ""


def check_content(content: str) -> str:
    if not content.strip():
        raise ToolError("A note can't be empty.")
    if len(content) > MAX_LENGTH:
        raise ToolError(f"A note can hold at most {MAX_LENGTH} characters; this one would have {len(content)}. "
                        "Shorten it or split it into several notes.")
    return content


def appended(current: str, addition: str) -> str:
    if not current.strip():
        return addition
    return current.rstrip("\n") + "\n" + addition


async def find_note(api: RedCheckAPI, note_id: int) -> dict[str, Any]:
    return find_by_id(await api.get("/notes") or [], note_id, "Note", NOT_FOUND_HINT)


def register(mcp: FastMCP, api: RedCheckAPI) -> None:

    @mcp.tool(annotations=READ)
    async def list_notes(
        query: Annotated[str | None, Field(description="Only notes containing this text (case-insensitive).")] = None,
    ) -> dict[str, Any]:
        """The user's notes, most recently edited first: id, first line, length and dates. get_note reads one whole."""
        notes = await api.get("/notes") or []
        if query and query.strip():
            needle = query.strip().casefold()
            notes = [n for n in notes if needle in str(n.get("content", "")).casefold()]
        return {"notes": [{
            "id": n.get("id"),
            "firstLine": first_line(n.get("content") or ""),
            "length": len(n.get("content") or ""),
            "createdAt": n.get("createdAt"),
            "updatedAt": n.get("updatedAt"),
        } for n in notes]}

    @mcp.tool(annotations=READ)
    async def get_note(note_id: NoteId) -> dict[str, Any]:
        """One note's full Markdown content. Keep its updatedAt: update_note asks for it."""
        return await find_note(api, note_id)

    @mcp.tool(annotations=WRITE)
    async def create_note(
        content: Annotated[str, Field(description=f"Markdown, at most {MAX_LENGTH} characters. Checklists "
                                                  "(- [ ] item) can be ticked in the app.")],
    ) -> dict[str, Any]:
        """Create a note in Markdown."""
        return {"note": await api.post("/notes", json={"content": check_content(content)})}

    @mcp.tool(annotations=SET)
    async def update_note(
        note_id: NoteId,
        content: Annotated[str, Field(description="Markdown: the whole new text (replace) or the text to add "
                                                  "at the end (append).")],
        expected_updated_at: Annotated[str, Field(description="The note's updatedAt as you last read it. If the "
                                                              "note changed since, nothing is written.")],
        mode: Annotated[Literal["replace", "append"], Field(description="replace the whole note, or append to "
                                                                        "its end on a new line.")] = "replace",
    ) -> dict[str, Any]:
        """Rewrite a note or add to its end. Read it first with get_note.

        Refuses if the user edited it meanwhile, so their changes aren't lost."""
        current = await find_note(api, note_id)
        if not same_moment(str(current.get("updatedAt")), expected_updated_at):
            raise ToolError(f"The note changed since you read it (updatedAt is now {current.get('updatedAt')}). "
                            "Read it again with get_note and apply your change to the new text.")
        new_content = appended(current.get("content") or "", content) if mode == "append" else content
        return {"note": await api.put(f"/notes/{note_id}", json={"content": check_content(new_content)})}

    @mcp.tool(annotations=DESTRUCTIVE)
    async def delete_note(note_id: NoteId) -> dict[str, Any]:
        """Delete a note for good: notes have no trash. Confirm with the user first."""
        await api.delete(f"/notes/{note_id}")
        return {"deleted": True, "noteId": note_id}
