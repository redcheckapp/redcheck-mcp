"""Overview, history, progress, trash, tasks and subjects."""

import pytest
from conftest import SUBJECTS, call, task
from mcp.server.fastmcp.exceptions import ToolError

pytestmark = pytest.mark.anyio


async def test_get_overview(server, fake):
    fake.on("GET", "/subjects/with-tasks", [
        {**SUBJECTS[0], "tasks": [task(10), task(11, completed=True, completedDate="2026-12-07T09:00:00")]},
    ])
    result = await call(server, "get_overview")
    assert result["pendingTasks"] == 1
    subject = result["subjects"][0]
    assert subject["name"] == "Maths"
    assert [t["id"] for t in subject["tasks"]] == [10, 11]
    assert "description" not in subject["tasks"][0]  # empty values are dropped


async def test_list_tasks_filters_and_names_subjects(server, fake):
    fake.on("GET", "/subjects", SUBJECTS)
    fake.on("GET", "/tasks", [task(1), task(2, completed=True), task(3, subject_id=2, overdue=True)])
    result = await call(server, "list_tasks", {"from_date": "2026-12-01", "to_date": "2026-12-07",
                                               "status": "pending"})
    assert fake.last("GET", "/tasks").params == {"from": "2026-12-01", "to": "2026-12-07"}
    assert [t["id"] for t in result["tasks"]] == [1, 3]
    assert result["tasks"][1]["subject"] == "Work"

    result = await call(server, "list_tasks", {"from_date": "2026-12-01", "to_date": "2026-12-07",
                                               "subject": "work"})
    assert [t["id"] for t in result["tasks"]] == [3]


async def test_get_day_history(server, fake):
    fake.on("GET", "/tasks/history", {"firstDate": "2026-11-01", "lastDate": "2026-12-06"})
    fake.on("GET", "/tasks/history/2026-12-05", {"date": "2026-12-05", "summary": {"total": 2}})
    fake.on("GET", "/tasks/history/2026-10-01", None, status=404)
    assert (await call(server, "get_day_history"))["firstDate"] == "2026-11-01"
    assert (await call(server, "get_day_history", {"date": "2026-12-05"}))["summary"] == {"total": 2}
    missing = await call(server, "get_day_history", {"date": "2026-10-01"})
    assert missing["found"] is False


async def test_get_progress(server, fake):
    fake.on("GET", "/progress/day", {"date": "2026-12-05", "totalTasks": 4, "completedTasks": 3})
    fake.on("GET", "/progress/heatmap", [{"date": "2026-12-05"}])
    assert (await call(server, "get_progress", {"date": "2026-12-05"}))["completedTasks"] == 3
    assert fake.last("GET", "/progress/day").params == {"date": "2026-12-05"}
    assert (await call(server, "get_progress"))["days"] == [{"date": "2026-12-05"}]


async def test_list_trash(server, fake):
    deleted_subject = {"id": 3, "name": "Old", "deleted": True, "archived": False}
    # Active subjects first, then the ones in the trash.
    fake.on("GET", "/subjects", SUBJECTS).then("GET", "/subjects", [deleted_subject])
    fake.on("GET", "/subjects/1/tasks", [task(5, deleted=True)])
    fake.on("GET", "/subjects/2/tasks", [])
    fake.on("GET", "/subjects/3/tasks", [task(6, subject_id=3, deleted=True)])
    result = await call(server, "list_trash")
    assert [s.params for s in fake.requests("GET", "/subjects")] == [{}, {"deleted": "true"}]
    assert [s["name"] for s in result["subjects"]] == ["Old"]
    assert [(t["id"], t["subject"]) for t in result["tasks"]] == [(5, "Maths"), (6, "Old")]
    assert fake.last("GET", "/subjects/3/tasks").params == {"deleted": "true"}


async def test_create_tasks_resolves_subjects_and_reports_failures(server, fake):
    fake.on("GET", "/subjects", SUBJECTS)
    fake.on("POST", "/subjects/1/tasks", task(20, title="Exam prep"), status=201)
    result = await call(server, "create_tasks", {"tasks": [
        {"subject": "maths", "title": "Exam prep", "deadline": "2026-12-09T16:30:00Z", "priority": "HIGH"},
        {"subject": "Chemistry", "title": "Lab report"},
    ]})
    assert fake.last("POST", "/subjects/1/tasks").body == {
        "title": "Exam prep", "description": None, "deadline": "2026-12-09T17:30:00", "priority": "HIGH"}
    assert [t["id"] for t in result["created"]] == [20]
    assert result["failed"][0]["title"] == "Lab report"
    assert "Existing subjects: Maths, Work" in result["failed"][0]["error"]


async def test_create_tasks_fails_when_nothing_was_created(server, fake):
    fake.on("GET", "/subjects", SUBJECTS)
    with pytest.raises(ToolError, match="No task was created"):
        await call(server, "create_tasks", {"tasks": [{"subject": "Chemistry", "title": "Lab report"}]})


async def test_update_task_keeps_what_is_not_given(server, fake):
    fake.on("GET", "/subjects", SUBJECTS)
    fake.on("GET", "/subjects/1/tasks", [task(7, description="Chapter 3", deadline="2026-12-10T10:00:00")])
    fake.on("PUT", "/subjects/1/tasks/7", task(7, title="Read chapter 4"))
    await call(server, "update_task", {"task_id": 7, "subject_id": 1, "title": "Read chapter 4"})
    assert fake.last("PUT", "/subjects/1/tasks/7").body == {
        "title": "Read chapter 4", "description": "Chapter 3", "deadline": "2026-12-10T10:00:00", "priority": None}

    await call(server, "update_task", {"task_id": 7, "subject_id": 1, "deadline": "", "priority": "LOW"})
    body = fake.last("PUT", "/subjects/1/tasks/7").body
    assert body["deadline"] is None and body["priority"] == "LOW" and body["title"] == "Task 7"


async def test_update_task_errors(server, fake):
    with pytest.raises(ToolError, match="Nothing to change"):
        await call(server, "update_task", {"task_id": 7, "subject_id": 1})
    fake.on("GET", "/subjects/1/tasks", [])
    with pytest.raises(ToolError, match="not found in subject 1"):
        await call(server, "update_task", {"task_id": 7, "subject_id": 1, "title": "x"})


async def test_set_task_completed_delete_and_restore(server, fake):
    fake.on("GET", "/subjects", SUBJECTS)
    fake.on("PATCH", "/subjects/1/tasks/7/complete", task(7, completed=True))
    fake.on("DELETE", "/subjects/1/tasks/7", None, status=204)
    fake.on("PATCH", "/subjects/1/tasks/7/restore", task(7))
    assert (await call(server, "set_task_completed", {"task_id": 7, "subject_id": 1, "completed": True}))["task"]["completed"]
    assert fake.last("PATCH", "/subjects/1/tasks/7/complete").body == {"completed": True}
    assert (await call(server, "delete_task", {"task_id": 7, "subject_id": 1}))["deleted"] is True
    assert (await call(server, "restore_task", {"task_id": 7, "subject_id": 1}))["task"]["subject"] == "Maths"


async def test_api_errors_reach_the_agent(server, fake):
    fake.on("PATCH", "/subjects/1/tasks/9/complete", {"detail": "Task not found"}, status=404)
    with pytest.raises(ToolError, match="Task not found"):
        await call(server, "set_task_completed", {"task_id": 9, "subject_id": 1, "completed": True})


async def test_subjects(server, fake):
    fake.on("GET", "/subjects", SUBJECTS)
    assert [s["name"] for s in (await call(server, "list_subjects", {"include_archived": False}))["subjects"]] == ["Maths"]

    fake.on("POST", "/subjects", {"id": 4, "name": "Chemistry", "archived": False}, status=201)
    assert (await call(server, "create_subject", {"name": " Chemistry "}))["subject"]["id"] == 4
    assert fake.last("POST", "/subjects").body == {"name": "Chemistry", "description": None}

    fake.on("PUT", "/subjects/1", {"id": 1, "name": "Mathematics"})
    await call(server, "update_subject", {"subject": "Maths", "name": "Mathematics"})
    assert fake.last("PUT", "/subjects/1").body == {"name": "Mathematics", "description": "Algebra"}

    fake.on("PATCH", "/subjects/2/archive", {"id": 2, "name": "Work", "archived": False})
    await call(server, "set_subject_archived", {"subject": 2, "archived": False})
    assert fake.last("PATCH", "/subjects/2/archive").body == {"archived": False}

    fake.on("DELETE", "/subjects/1", None, status=204)
    assert (await call(server, "delete_subject", {"subject": "maths"}))["subjectId"] == 1


async def test_restore_subject_looks_in_the_trash(server, fake):
    fake.on("GET", "/subjects", [{"id": 3, "name": "Old", "deleted": True}])
    fake.on("PATCH", "/subjects/3/restore", {"id": 3, "name": "Old"})
    await call(server, "restore_subject", {"subject": "old"})
    assert fake.last("GET", "/subjects").params == {"deleted": "true"}
    assert fake.requests("PATCH", "/subjects/3/restore")
