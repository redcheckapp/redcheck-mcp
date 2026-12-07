"""Notes and SmartCheck AI."""

import pytest
from conftest import call
from mcp.server.fastmcp.exceptions import ToolError

from redcheck_mcp.tools.notes import appended, first_line

pytestmark = pytest.mark.anyio

NOTE = {"id": 60, "content": "# Weekend\n- [ ] Buy paint\n- [x] Call mum", "createdAt": "2026-12-05T10:00:00",
        "updatedAt": "2026-12-06T18:30:00.123456"}
OTHER = {"id": 61, "content": "Gift ideas", "createdAt": "2026-12-01T10:00:00", "updatedAt": "2026-12-01T10:00:00"}


def test_first_line_strips_markdown():
    assert first_line(NOTE["content"]) == "Weekend"
    assert first_line("\n\n- [ ] Buy paint") == "Buy paint"
    assert first_line("x" * 100).endswith("…")


def test_appended_adds_a_new_line():
    assert appended("a\n- one\n", "- two") == "a\n- one\n- two"
    assert appended("", "first") == "first"


async def test_list_and_get_notes(server, fake):
    fake.on("GET", "/notes", [NOTE, OTHER])
    listed = await call(server, "list_notes", {"query": "PAINT"})
    assert listed["notes"] == [{"id": 60, "firstLine": "Weekend", "length": len(NOTE["content"]),
                                "createdAt": NOTE["createdAt"], "updatedAt": NOTE["updatedAt"]}]
    assert (await call(server, "get_note", {"note_id": 61}))["content"] == "Gift ideas"
    with pytest.raises(ToolError, match="Note 99 was not found"):
        await call(server, "get_note", {"note_id": 99})


async def test_create_note_checks_length(server, fake):
    fake.on("POST", "/notes", NOTE, status=201)
    await call(server, "create_note", {"content": "# Plan"})
    assert fake.last("POST", "/notes").body == {"content": "# Plan"}
    with pytest.raises(ToolError, match="at most 5000"):
        await call(server, "create_note", {"content": "x" * 5001})
    with pytest.raises(ToolError, match="empty"):
        await call(server, "create_note", {"content": "   "})
    assert len(fake.requests("POST", "/notes")) == 1


async def test_update_note_append(server, fake):
    fake.on("GET", "/notes", [NOTE])
    fake.on("PUT", "/notes/60", NOTE)
    await call(server, "update_note", {"note_id": 60, "content": "- [ ] Clean brushes", "mode": "append",
                                       "expected_updated_at": "2026-12-06T18:30:00.123456"})
    assert fake.last("PUT", "/notes/60").body == {"content": NOTE["content"] + "\n- [ ] Clean brushes"}


async def test_update_note_refuses_if_it_changed(server, fake):
    fake.on("GET", "/notes", [NOTE])
    with pytest.raises(ToolError, match="changed since you read it"):
        await call(server, "update_note", {"note_id": 60, "content": "new", "expected_updated_at": "2026-12-06T18:00:00"})
    assert not fake.requests("PUT", "/notes/60")


async def test_update_note_checks_the_final_length(server, fake):
    fake.on("GET", "/notes", [NOTE])
    with pytest.raises(ToolError, match="at most 5000"):
        await call(server, "update_note", {"note_id": 60, "content": "x" * 4990, "mode": "append",
                                           "expected_updated_at": NOTE["updatedAt"]})


async def test_delete_note(server, fake):
    fake.on("DELETE", "/notes/60", None, status=204)
    assert (await call(server, "delete_note", {"note_id": 60}))["deleted"] is True


async def test_run_ai_plan_waits_for_the_plan(server, fake):
    plan = {"nivelRiesgo": "LOW", "planDeHoy": []}
    fake.on("POST", "/ai/analyze", "Analysis started in the background.")
    fake.on("GET", "/ai/today/analysis", None, status=404).then("GET", "/ai/today/analysis", plan)
    result = await call(server, "run_ai_plan", {"lang": "en"})
    assert fake.last("POST", "/ai/analyze").params == {"lang": "en"}
    assert result == {"status": "ready", "plan": plan}


async def test_run_ai_plan_gives_up_politely(server, fake):
    fake.on("POST", "/ai/analyze", "Analysis started in the background.")
    fake.on("GET", "/ai/today/analysis", None, status=404)
    assert (await call(server, "run_ai_plan"))["status"] == "running"


async def test_run_ai_plan_without_pending_tasks(server, fake):
    fake.on("POST", "/ai/analyze", "No pending tasks to analyze.", status=400)
    with pytest.raises(ToolError, match="No pending tasks"):
        await call(server, "run_ai_plan")


async def test_get_ai_plan(server, fake):
    fake.on("GET", "/ai/today/analysis", None, status=404)
    assert (await call(server, "get_ai_plan"))["status"] == "none"
    fake.on("GET", "/ai/today/analysis", '{"nivelRiesgo": "HIGH"}')
    assert (await call(server, "get_ai_plan"))["plan"] == {"nivelRiesgo": "HIGH"}
