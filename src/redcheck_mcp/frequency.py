"""Recurrence in a friendly form, translated to and from the backend's frequency strings.

The backend accepts exactly: DAILY, WEEKLY, BIWEEKLY, MONTHLY (YEARLY for event series),
'0 0 0 * * <days>' with days 0-6 and Sunday=0, and 'MONTHLY:<1-31|LAST>'.
"""

from __future__ import annotations

PRESETS = ("daily", "weekly", "biweekly", "monthly")
WEEKDAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")  # index = backend day number
WEEKDAY_NAMES = {
    **{day: i for i, day in enumerate(WEEKDAYS)},
    **{name: i for i, name in enumerate(("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"))},
}
CRON_PREFIX = "0 0 0 * * "
MONTHLY_PREFIX = "MONTHLY:"

FREQUENCY_HELP = ("Give exactly one of: frequency (daily, weekly, biweekly, monthly{yearly}), weekdays "
                  "(e.g. [\"mon\", \"thu\"]) or day_of_month (1-31, or \"last\").")


def build_frequency(frequency: str | None, weekdays: list[str] | None, day_of_month: int | str | None,
                    *, allow_yearly: bool = False) -> str:
    given = [name for name, value in (("frequency", frequency), ("weekdays", weekdays),
                                      ("day_of_month", day_of_month)) if value not in (None, [], "")]
    help_text = FREQUENCY_HELP.format(yearly=", yearly" if allow_yearly else "")
    if len(given) != 1:
        raise ValueError(f"The recurrence is ambiguous or missing. {help_text}")
    if frequency:
        presets = PRESETS + (("yearly",) if allow_yearly else ())
        key = frequency.strip().lower()
        if key not in presets:
            raise ValueError(f"Unknown frequency '{frequency}'. {help_text}")
        return key.upper()
    if weekdays:
        days = set()
        for day in weekdays:
            number = WEEKDAY_NAMES.get(day.strip().lower())
            if number is None:
                raise ValueError(f"Unknown weekday '{day}'. Use mon, tue, wed, thu, fri, sat or sun.")
            days.add(number)
        return CRON_PREFIX + ",".join(str(d) for d in sorted(days))
    if isinstance(day_of_month, str) and day_of_month.strip().lower() == "last":
        return MONTHLY_PREFIX + "LAST"
    try:
        day = int(day_of_month)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ValueError(f"day_of_month must be 1-31 or \"last\", not '{day_of_month}'.") from None
    if not 1 <= day <= 31:
        raise ValueError(f"day_of_month must be 1-31 or \"last\", not {day}.")
    return f"{MONTHLY_PREFIX}{day}"


def describe_frequency(frequency: str | None) -> str | None:
    """A backend frequency in words, for results."""
    if not frequency:
        return None
    if frequency.startswith(CRON_PREFIX):
        try:
            days = [WEEKDAYS[int(d)] for d in frequency[len(CRON_PREFIX):].split(",")]
        except (ValueError, IndexError):
            return frequency
        # Monday first, as people read a week
        days.sort(key=lambda d: (WEEKDAYS.index(d) + 6) % 7)
        return "every " + ", ".join(days)
    if frequency.startswith(MONTHLY_PREFIX):
        day = frequency[len(MONTHLY_PREFIX):]
        return "monthly on the last day" if day == "LAST" else f"monthly on day {day}"
    return frequency.lower()
