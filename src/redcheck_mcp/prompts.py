"""Prompts: ready-made conversations a person can start from their client."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP


def register(mcp: FastMCP) -> None:

    @mcp.prompt(title="Plan my day")
    def plan_my_day() -> str:
        """Look at today and agree on an order to do things in."""
        return (
            "Help me plan my day in RedCheck. Call get_overview, and list_events for today. "
            "Propose an order for my pending tasks, putting overdue and high-priority ones first and fitting them "
            "around today's events. If I want SmartCheck AI's opinion, call run_ai_plan and compare. "
            "Don't change anything without asking me."
        )

    @mcp.prompt(title="Brain dump")
    def brain_dump(text: str) -> str:
        """Turn free text into tasks, confirming before creating them."""
        return (
            "Turn what I wrote below into RedCheck tasks. Call list_subjects first and match each task to one of my "
            "subjects; if one doesn't fit any, ask me instead of creating a subject. Suggest deadlines and priorities "
            "only when the text implies them. Show me the list and wait for my OK, then create them all with one "
            f"create_tasks call.\n\n---\n{text}"
        )

    @mcp.prompt(title="End of day")
    def end_of_day() -> str:
        """Close the day: tick what's done and move what isn't."""
        return (
            "Let's close my day in RedCheck. Call get_overview and go through today's pending and overdue tasks with "
            "me: for each one, ask whether I did it (set_task_completed), want to move it (update_task with a new "
            "deadline) or drop it (delete_task). Finish with a one-line summary of the day."
        )

    @mcp.prompt(title="Weekly review")
    def weekly_review() -> str:
        """Look back at the last seven days and adjust the next ones."""
        return (
            "Do a weekly review of my RedCheck. Use list_tasks for the last 7 days, get_progress for the daily "
            "completion, and list_routines for streaks. Tell me what went well, what keeps slipping and which "
            "routines are breaking. Then suggest at most three concrete changes for next week and apply only the "
            "ones I accept."
        )

    @mcp.prompt(title="Note to tasks")
    def note_to_tasks(note_id: str) -> str:
        """Turn the pending items of a note into tasks."""
        return (
            f"Read my RedCheck note {note_id} with get_note. Find the things to do in it (unticked checklist items, "
            "lines that read like to-dos) and propose them as tasks, matched to my subjects (list_subjects). Wait for "
            "my OK, create them with create_tasks, then offer to tick those items in the note with update_note."
        )
