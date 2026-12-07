"""Routines, calendar events, categories and event series."""

import pytest
from conftest import SUBJECTS, call
from mcp.server.fastmcp.exceptions import ToolError

pytestmark = pytest.mark.anyio

ROUTINE = {"id": 30, "title": "Gym", "description": None, "frequency": "0 0 0 * * 1,4", "time": "07:00:00",
           "endDate": None, "active": True, "nextOccurrence": "2026-12-10T07:00:00", "currentStreak": 3,
           "longestStreak": 5, "completionRate": 0.8, "subjectId": 1}
CATEGORIES = [{"id": 8, "name": "Exams", "color": "#DC2626"}]
EVENT = {"id": 40, "title": "Algebra exam", "description": None, "startDateTime": "2026-12-15T09:00:00",
         "endDateTime": "2026-12-15T11:00:00", "allDay": False, "categoryId": 8, "recurringEventId": None}
SERIES = {"id": 50, "title": "Piano class", "description": None, "allDay": False, "time": "18:00:00",
          "durationMinutes": 60, "frequency": "WEEKLY", "endDate": None, "active": True, "categoryId": None}


async def test_list_routines(server, fake):
    fake.on("GET", "/recurring-tasks", [ROUTINE, {**ROUTINE, "id": 31, "subjectId": 2}])
    fake.on("GET", "/subjects", SUBJECTS)
    result = await call(server, "list_routines", {"active": True, "subject": "maths"})
    assert fake.last("GET", "/recurring-tasks").params == {"active": "true"}
    assert result["routines"] == [{
        "id": 30, "subjectId": 1, "subject": "Maths", "title": "Gym", "repeats": "every mon, thu", "time": "07:00:00",
        "active": True, "nextOccurrence": "2026-12-10T07:00:00", "currentStreak": 3, "longestStreak": 5,
        "completionRate": 0.8}]


async def test_create_routine(server, fake):
    fake.on("GET", "/subjects", SUBJECTS)
    fake.on("POST", "/subjects/1/recurring-tasks", ROUTINE, status=201)
    await call(server, "create_routine", {"subject": "Maths", "title": "Gym", "weekdays": ["mon", "thu"],
                                          "time": "07:00", "end_date": "2027-06-30"})
    assert fake.last("POST", "/subjects/1/recurring-tasks").body == {
        "title": "Gym", "description": None, "frequency": "0 0 0 * * 1,4", "time": "07:00:00",
        "endDate": "2027-06-30", "subjectId": 1}


async def test_create_routine_needs_exactly_one_recurrence(server, fake):
    fake.on("GET", "/subjects", SUBJECTS)
    with pytest.raises(ToolError, match="ambiguous or missing"):
        await call(server, "create_routine", {"subject": "Maths", "title": "Gym"})


async def test_update_routine_merges_with_the_current_one(server, fake):
    fake.on("GET", "/recurring-tasks", [ROUTINE])
    fake.on("GET", "/subjects", SUBJECTS)
    fake.on("PUT", "/subjects/1/recurring-tasks/30", ROUTINE)
    await call(server, "update_routine", {"routine_id": 30, "day_of_month": "last", "time": ""})
    assert fake.last("PUT", "/subjects/1/recurring-tasks/30").body == {
        "title": "Gym", "description": None, "frequency": "MONTHLY:LAST", "time": None, "endDate": None,
        "subjectId": 1}


async def test_set_routine_active_and_delete(server, fake):
    fake.on("GET", "/recurring-tasks", [ROUTINE])
    fake.on("GET", "/subjects", SUBJECTS)
    fake.on("PATCH", "/subjects/1/recurring-tasks/30/active", {**ROUTINE, "active": False})
    fake.on("DELETE", "/subjects/1/recurring-tasks/30", None, status=204)
    assert (await call(server, "set_routine_active", {"routine_id": 30, "active": False}))["routine"]["active"] is False
    assert fake.last("PATCH", "/subjects/1/recurring-tasks/30/active").body == {"active": False}
    assert (await call(server, "delete_routine", {"routine_id": 30}))["title"] == "Gym"
    with pytest.raises(ToolError, match="Routine 99 was not found"):
        await call(server, "delete_routine", {"routine_id": 99})


async def test_list_events(server, fake):
    fake.on("GET", "/calendar-events", [EVENT])
    fake.on("GET", "/event-categories", CATEGORIES)
    result = await call(server, "list_events", {"from_date": "2026-12-14", "to_date": "2026-12-20"})
    assert fake.last("GET", "/calendar-events").params == {"from": "2026-12-14", "to": "2026-12-20"}
    assert result["events"][0]["category"] == "Exams"
    assert result["events"][0]["start"] == "2026-12-15T09:00:00"


async def test_create_and_update_event(server, fake):
    fake.on("GET", "/event-categories", CATEGORIES)
    fake.on("POST", "/calendar-events", EVENT, status=201)
    fake.on("PUT", "/calendar-events/40", EVENT)
    await call(server, "create_event", {"title": "Algebra exam", "start": "2026-12-15T08:00:00Z",
                                        "end": "2026-12-15T11:00", "category": "exams"})
    assert fake.last("POST", "/calendar-events").body == {
        "title": "Algebra exam", "description": None, "startDateTime": "2026-12-15T09:00:00",
        "endDateTime": "2026-12-15T11:00:00", "allDay": False, "categoryId": 8}
    await call(server, "update_event", {"event_id": 40, "title": "Algebra exam", "start": "2026-12-16",
                                        "all_day": True})
    assert fake.last("PUT", "/calendar-events/40").body["allDay"] is True
    with pytest.raises(ToolError, match="no event category 'Birthdays'"):
        await call(server, "create_event", {"title": "x", "start": "2026-12-15T09:00", "category": "Birthdays"})


async def test_delete_event_and_categories(server, fake):
    fake.on("DELETE", "/calendar-events/40", None, status=204)
    fake.on("GET", "/event-categories", CATEGORIES)
    fake.on("POST", "/event-categories", {"id": 9, "name": "Family", "color": "#16A34A"}, status=201)
    assert (await call(server, "delete_event", {"event_id": 40}))["deleted"] is True
    assert (await call(server, "list_event_categories"))["categories"] == CATEGORIES
    await call(server, "create_event_category", {"name": "Family", "color": "#16A34A"})
    assert fake.last("POST", "/event-categories").body == {"name": "Family", "color": "#16A34A"}


async def test_event_series(server, fake):
    fake.on("GET", "/recurring-calendar-events", [SERIES])
    fake.on("GET", "/event-categories", CATEGORIES)
    fake.on("POST", "/recurring-calendar-events", SERIES, status=201)
    fake.on("PUT", "/recurring-calendar-events/50", SERIES)
    fake.on("PATCH", "/recurring-calendar-events/50/active", {**SERIES, "active": False})
    fake.on("DELETE", "/recurring-calendar-events/50", None, status=204)

    assert (await call(server, "list_event_series", {"active": True}))["series"][0]["repeats"] == "weekly"

    await call(server, "create_event_series", {"title": "Birthday", "frequency": "yearly", "all_day": True,
                                               "category": 8})
    body = fake.last("POST", "/recurring-calendar-events").body
    assert body["frequency"] == "YEARLY" and body["categoryId"] == 8 and body["allDay"] is True

    await call(server, "update_event_series", {"series_id": 50, "weekdays": ["tue"], "duration_minutes": 90})
    assert fake.last("PUT", "/recurring-calendar-events/50").body == {
        "title": "Piano class", "description": None, "allDay": False, "time": "18:00:00", "durationMinutes": 90,
        "frequency": "0 0 0 * * 2", "endDate": None, "categoryId": None}

    assert (await call(server, "set_event_series_active", {"series_id": 50, "active": False}))["series"]["active"] is False
    assert (await call(server, "delete_event_series", {"series_id": 50}))["deleted"] is True
