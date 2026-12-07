"""What the server exposes: tool names and annotations, resources and prompts."""

import pytest

pytestmark = pytest.mark.anyio

READ_ONLY = {
    "get_overview", "list_tasks", "get_day_history", "get_progress", "list_trash", "list_subjects", "list_routines",
    "list_events", "list_event_categories", "list_event_series", "list_notes", "get_note", "get_ai_plan",
}
DESTRUCTIVE = {"delete_routine", "delete_event", "delete_event_series", "delete_note"}
WRITES = {
    "create_tasks", "update_task", "set_task_completed", "delete_task", "restore_task",
    "create_subject", "update_subject", "set_subject_archived", "delete_subject", "restore_subject",
    "create_routine", "update_routine", "set_routine_active",
    "create_event", "update_event", "create_event_category", "create_event_series", "update_event_series",
    "set_event_series_active",
    "create_note", "update_note", "run_ai_plan",
}
NOT_EXPOSED = ("force", "password", "alias", "account", "feedback", "notification", "admin", "login")


async def test_tools_and_their_annotations(server):
    tools = {tool.name: tool for tool in await server.list_tools()}
    assert set(tools) == READ_ONLY | DESTRUCTIVE | WRITES
    for name, tool in tools.items():
        hints = tool.annotations
        assert tool.description, f"{name} has no description"
        assert hints is not None, f"{name} has no annotations"
        assert hints.readOnlyHint is (name in READ_ONLY), name
        assert hints.destructiveHint is (name in DESTRUCTIVE), name
        assert not any(word in name for word in NOT_EXPOSED), name


async def test_time_parameters_mention_the_time_zone(server):
    for tool in await server.list_tools():
        for param, schema in tool.inputSchema.get("properties", {}).items():
            if param in ("deadline", "start", "end", "from_date", "to_date", "date", "time", "end_date"):
                assert "Europe/Madrid" in str(schema), f"{tool.name}.{param}"


async def test_resources(server):
    assert [str(r.uri) for r in await server.list_resources()] == ["redcheck://guide"]
    templates = await server.list_resource_templates()
    assert [t.uriTemplate for t in templates] == ["redcheck://notes/{note_id}"]
    contents = list(await server.read_resource("redcheck://guide"))
    assert "Europe/Madrid" in contents[0].content


async def test_note_resource(server, fake):
    fake.on("GET", "/notes", [{"id": 60, "content": "# Weekend", "updatedAt": "2026-12-06T18:30:00"}])
    contents = list(await server.read_resource("redcheck://notes/60"))
    assert contents[0].content == "# Weekend"
    assert contents[0].mime_type == "text/markdown"


async def test_prompts(server):
    names = {p.name for p in await server.list_prompts()}
    assert names == {"plan_my_day", "brain_dump", "end_of_day", "weekly_review", "note_to_tasks"}
    result = await server.get_prompt("brain_dump", {"text": "buy paint, call mum"})
    assert "buy paint, call mum" in result.messages[0].content.text
