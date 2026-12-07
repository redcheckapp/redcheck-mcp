"""Resources: context an agent or a person can attach to a conversation."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from .api import RedCheckAPI
from .tools.notes import find_note

GUIDE = """\
# How RedCheck works

RedCheck is a planner for tasks, routines and a calendar, with an AI that suggests the order to do things in.

- **Subjects** group everything: a course, a project, an area of life. Every task and routine belongs to one.
  They can be archived (kept, out of the way) or moved to the trash.
- **Tasks** have a title, an optional description, an optional deadline and a priority (LOW, MEDIUM, HIGH;
  MEDIUM is the default and the app shows no badge for it). A task is pending, completed, or overdue when its
  deadline passed while pending. Deleting a task moves it to the trash, from where it can be restored; the trash
  is emptied automatically after a while.
- **Routines** are tasks that repeat (daily, on some weekdays, on a day of the month...). Each day it is due,
  RedCheck creates a normal task for it. Routines can be paused, and keep streaks.
- **Calendar events** are things that happen at a time (a class, an appointment, an exam), not things to do.
  They can repeat as an event series and have a colored category.
- **Notes** are free Markdown text, up to 5000 characters. Checklists (`- [ ] item`) can be ticked in the app.
  Deleting a note is permanent.
- **Day history**: at midnight RedCheck keeps a fixed record of how the day's list ended.
- **SmartCheck AI** builds today's plan from the pending tasks and the user's history.

## Conventions for agents

- All dates and times are local to **Europe/Madrid**.
- Start with `get_overview`. Ask before creating subjects; never guess one that doesn't exist.
- Confirm with the user before deleting anything or creating many items at once.
"""


def register(mcp: FastMCP, api: RedCheckAPI) -> None:

    @mcp.resource("redcheck://guide", name="guide", title="How RedCheck works", mime_type="text/markdown")
    def guide() -> str:
        """How RedCheck is organised, and the conventions agents should follow."""
        return GUIDE

    @mcp.resource("redcheck://notes/{note_id}", name="note", title="RedCheck note", mime_type="text/markdown")
    async def note(note_id: str) -> str:
        """One of the user's notes, as Markdown."""
        return (await find_note(api, int(note_id))).get("content") or ""
