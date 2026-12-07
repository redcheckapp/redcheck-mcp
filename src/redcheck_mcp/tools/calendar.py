"""Calendar: events (appointments, classes, exams), their categories and recurring event series."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field

from ..api import RedCheckAPI
from ..frequency import build_frequency, describe_frequency
from ..times import DATE_HINT, DATETIME_HINT, TIME_HINT, to_local_date, to_local_datetime, to_local_time
from .common import DESTRUCTIVE, READ, SET, WRITE, clearable, compact, find_by_id

EventId = Annotated[int, Field(description="The event's id, from list_events.")]
SeriesId = Annotated[int, Field(description="The series' id, from list_event_series.")]
CategoryRef = Annotated[str | int | None, Field(description="Category name (case-insensitive) or id; optional.")]
Frequency = Annotated[Literal["daily", "weekly", "biweekly", "monthly", "yearly"] | None,
                      Field(description="A simple repetition. Use this, weekdays or day_of_month, not several.")]
Weekdays = Annotated[list[str] | None, Field(description='Days of the week it repeats on, e.g. ["tue", "thu"].')]
DayOfMonth = Annotated[int | Literal["last"] | None, Field(description='Day of the month: 1-31, or "last".')]
SERIES_HINT = "list_event_series shows every series with its id."


class Categories:
    def __init__(self, items: list[dict[str, Any]]):
        self.items = items
        self._names = {c.get("id"): c.get("name") for c in items}

    @classmethod
    async def load(cls, api: RedCheckAPI) -> Categories:
        return cls(await api.get("/event-categories") or [])

    def name(self, category_id: Any) -> str | None:
        return self._names.get(category_id)

    def resolve(self, ref: str | int | None) -> int | None:
        if ref is None or (isinstance(ref, str) and not ref.strip()):
            return None
        text = str(ref).strip()
        for category in self.items:
            if str(category.get("name", "")).strip().casefold() == text.casefold():
                return category["id"]
        if text.isdigit() and int(text) in self._names:
            return int(text)
        names = ", ".join(sorted(str(c.get("name")) for c in self.items)) or "none yet"
        raise ToolError(f"There is no event category '{ref}'. Existing categories: {names}. "
                        "create_event_category makes a new one.")


def event_view(event: dict[str, Any], categories: Categories) -> dict[str, Any]:
    return compact({
        "id": event.get("id"),
        "title": event.get("title"),
        "description": event.get("description") or None,
        "start": event.get("startDateTime"),
        "end": event.get("endDateTime"),
        "allDay": event.get("allDay"),
        "categoryId": event.get("categoryId"),
        "category": categories.name(event.get("categoryId")),
        "seriesId": event.get("recurringEventId"),
    })


def series_view(series: dict[str, Any], categories: Categories) -> dict[str, Any]:
    return compact({
        "id": series.get("id"),
        "title": series.get("title"),
        "description": series.get("description") or None,
        "repeats": describe_frequency(series.get("frequency")),
        "allDay": series.get("allDay"),
        "time": series.get("time"),
        "durationMinutes": series.get("durationMinutes"),
        "endDate": series.get("endDate"),
        "active": series.get("active"),
        "nextOccurrence": series.get("nextOccurrence"),
        "categoryId": series.get("categoryId"),
        "category": categories.name(series.get("categoryId")),
    })


def _event_body(title: str, start: str, end: str | None, all_day: bool, description: str | None,
                category_id: int | None) -> dict[str, Any]:
    return {
        "title": title,
        "description": description or None,
        "startDateTime": to_local_datetime(start),
        "endDateTime": to_local_datetime(end) if end else None,
        "allDay": all_day,
        "categoryId": category_id,
    }


def register(mcp: FastMCP, api: RedCheckAPI) -> None:

    @mcp.tool(annotations=READ)
    async def list_events(
        from_date: Annotated[str, Field(description=f"First day, inclusive. {DATE_HINT}")],
        to_date: Annotated[str, Field(description=f"Last day, inclusive. {DATE_HINT}")],
    ) -> dict[str, Any]:
        """Calendar events in a date range, including occurrences of recurring series (they carry a seriesId)."""
        start, end = to_local_date(from_date), to_local_date(to_date)
        events = await api.get("/calendar-events", params={"from": start, "to": end}) or []
        categories = await Categories.load(api)
        return {"from": start, "to": end, "events": [event_view(e, categories) for e in events]}

    @mcp.tool(annotations=WRITE)
    async def create_event(
        title: Annotated[str, Field(min_length=1, max_length=100)],
        start: Annotated[str, Field(description=f"Start. {DATETIME_HINT} For an all-day event the time is ignored.")],
        end: Annotated[str | None, Field(description=f"End; omit it for a point in time. {DATETIME_HINT}")] = None,
        all_day: Annotated[bool, Field(description="All-day event; with an end, it can span several days.")] = False,
        description: Annotated[str | None, Field(max_length=500)] = None,
        category: CategoryRef = None,
    ) -> dict[str, Any]:
        """Add an event to the calendar: an appointment, a class, an exam. For something to do, use create_tasks."""
        categories = await Categories.load(api)
        body = _event_body(title, start, end, all_day, description, categories.resolve(category))
        return {"event": event_view(await api.post("/calendar-events", json=body), categories)}

    @mcp.tool(annotations=SET)
    async def update_event(
        event_id: EventId,
        title: Annotated[str, Field(min_length=1, max_length=100)],
        start: Annotated[str, Field(description=DATETIME_HINT)],
        end: Annotated[str | None, Field(description=DATETIME_HINT)] = None,
        all_day: bool = False,
        description: Annotated[str | None, Field(max_length=500)] = None,
        category: CategoryRef = None,
    ) -> dict[str, Any]:
        """Replace an event. Send every field as it should end up (read them from list_events first): left-out fields are cleared."""
        categories = await Categories.load(api)
        body = _event_body(title, start, end, all_day, description, categories.resolve(category))
        return {"event": event_view(await api.put(f"/calendar-events/{event_id}", json=body), categories)}

    @mcp.tool(annotations=DESTRUCTIVE)
    async def delete_event(event_id: EventId) -> dict[str, Any]:
        """Delete an event for good. To stop a whole recurring series, use set_event_series_active or delete_event_series."""
        await api.delete(f"/calendar-events/{event_id}")
        return {"deleted": True, "eventId": event_id}

    @mcp.tool(annotations=READ)
    async def list_event_categories() -> dict[str, Any]:
        """Event categories (name and color) the user has."""
        return {"categories": (await Categories.load(api)).items}

    @mcp.tool(annotations=WRITE)
    async def create_event_category(
        name: Annotated[str, Field(min_length=1, max_length=50)],
        color: Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$", description="Hex color like #4F46E5.")],
    ) -> dict[str, Any]:
        """Create an event category."""
        return {"category": await api.post("/event-categories", json={"name": name.strip(), "color": color})}

    async def find_series(series_id: int) -> dict[str, Any]:
        return find_by_id(await api.get("/recurring-calendar-events") or [], series_id, "Event series", SERIES_HINT)

    @mcp.tool(annotations=READ)
    async def list_event_series(
        active: Annotated[bool | None, Field(description="Only active (true) or paused (false) series.")] = None,
    ) -> dict[str, Any]:
        """Recurring events (a weekly class, a yearly birthday) and how they repeat."""
        series = await api.get("/recurring-calendar-events", params={"active": active}) or []
        categories = await Categories.load(api)
        return {"series": [series_view(s, categories) for s in series]}

    @mcp.tool(annotations=WRITE)
    async def create_event_series(
        title: Annotated[str, Field(min_length=1, max_length=100)],
        frequency: Frequency = None,
        weekdays: Weekdays = None,
        day_of_month: DayOfMonth = None,
        all_day: bool = False,
        time: Annotated[str | None, Field(description=f"Start time, unless all_day. {TIME_HINT}")] = None,
        duration_minutes: Annotated[int | None, Field(ge=0, description="Length; 0 for a point in time.")] = None,
        end_date: Annotated[str | None, Field(description=f"Last day it may repeat. {DATE_HINT}")] = None,
        description: Annotated[str | None, Field(max_length=500)] = None,
        category: CategoryRef = None,
    ) -> dict[str, Any]:
        """Create a recurring event. Give exactly one of frequency, weekdays or day_of_month."""
        categories = await Categories.load(api)
        body = {
            "title": title,
            "description": description,
            "allDay": all_day,
            "time": to_local_time(time) if time else None,
            "durationMinutes": duration_minutes,
            "frequency": build_frequency(frequency, weekdays, day_of_month, allow_yearly=True),
            "endDate": to_local_date(end_date) if end_date else None,
            "categoryId": categories.resolve(category),
        }
        created = await api.post("/recurring-calendar-events", json=body)
        return {"series": series_view(created, categories)}

    @mcp.tool(annotations=SET)
    async def update_event_series(
        series_id: SeriesId,
        title: Annotated[str | None, Field(max_length=100)] = None,
        description: Annotated[str | None, Field(max_length=500, description='"" clears it.')] = None,
        frequency: Frequency = None,
        weekdays: Weekdays = None,
        day_of_month: DayOfMonth = None,
        all_day: bool | None = None,
        time: Annotated[str | None, Field(description=f'"" removes it. {TIME_HINT}')] = None,
        duration_minutes: Annotated[int | None, Field(ge=0)] = None,
        end_date: Annotated[str | None, Field(description=f'"" removes it. {DATE_HINT}')] = None,
        category: Annotated[str | int | None, Field(description='Category name or id; "" removes it.')] = None,
    ) -> dict[str, Any]:
        """Change a recurring event. Fields left out keep their value."""
        current = await find_series(series_id)
        categories = await Categories.load(api)
        repeats = any(v not in (None, []) for v in (frequency, weekdays, day_of_month))
        new_time = clearable(time, current.get("time"))
        new_end = clearable(end_date, current.get("endDate"))
        body = {
            "title": title.strip() if title and title.strip() else current.get("title"),
            "description": clearable(description, current.get("description")),
            "allDay": current.get("allDay") if all_day is None else all_day,
            "time": to_local_time(new_time) if new_time else None,
            "durationMinutes": current.get("durationMinutes") if duration_minutes is None else duration_minutes,
            "frequency": (build_frequency(frequency, weekdays, day_of_month, allow_yearly=True)
                          if repeats else current.get("frequency")),
            "endDate": to_local_date(new_end) if new_end else None,
            "categoryId": current.get("categoryId") if category is None else categories.resolve(category),
        }
        updated = await api.put(f"/recurring-calendar-events/{series_id}", json=body)
        return {"series": series_view(updated, categories)}

    @mcp.tool(annotations=SET)
    async def set_event_series_active(
        series_id: SeriesId,
        active: Annotated[bool, Field(description="false pauses it, true resumes it.")],
    ) -> dict[str, Any]:
        """Pause a recurring event (no new occurrences) or resume it."""
        updated = await api.patch(f"/recurring-calendar-events/{series_id}/active", json={"active": active})
        return {"series": series_view(updated, await Categories.load(api))}

    @mcp.tool(annotations=DESTRUCTIVE)
    async def delete_event_series(series_id: SeriesId) -> dict[str, Any]:
        """Delete a recurring event for good. To stop it for a while, use set_event_series_active."""
        await api.delete(f"/recurring-calendar-events/{series_id}")
        return {"deleted": True, "seriesId": series_id}
