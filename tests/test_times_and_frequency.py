import pytest

from redcheck_mcp.frequency import build_frequency, describe_frequency
from redcheck_mcp.times import same_moment, to_local_date, to_local_datetime, to_local_time


def test_local_times_pass_through():
    assert to_local_datetime("2026-12-09T17:30") == "2026-12-09T17:30:00"


def test_offsets_are_converted_to_madrid():
    # December: Madrid is UTC+1
    assert to_local_datetime("2026-12-09T16:30:00Z") == "2026-12-09T17:30:00"
    # July: Madrid is UTC+2
    assert to_local_datetime("2026-07-01T08:00:00-04:00") == "2026-07-01T14:00:00"


def test_dates_and_times():
    assert to_local_date("2026-12-09") == "2026-12-09"
    assert to_local_date("2026-12-09T23:30:00Z") == "2026-12-10"
    assert to_local_time("08:05") == "08:05:00"


def test_invalid_values_explain_the_format():
    with pytest.raises(ValueError, match="Europe/Madrid"):
        to_local_datetime("tomorrow at five")
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        to_local_date("09/12/2026")


def test_same_moment_ignores_formatting():
    assert same_moment("2026-12-07T10:00:00.123000", "2026-12-07T10:00:00.123")
    assert not same_moment("2026-12-07T10:00:00", "2026-12-07T10:00:01")


@pytest.mark.parametrize("args, expected", [
    (("daily", None, None), "DAILY"),
    (("Biweekly", None, None), "BIWEEKLY"),
    ((None, ["thu", "Monday"], None), "0 0 0 * * 1,4"),
    ((None, ["sun", "sat"], None), "0 0 0 * * 0,6"),
    ((None, None, 15), "MONTHLY:15"),
    ((None, None, "last"), "MONTHLY:LAST"),
])
def test_build_frequency(args, expected):
    assert build_frequency(*args) == expected


def test_yearly_only_for_event_series():
    assert build_frequency("yearly", None, None, allow_yearly=True) == "YEARLY"
    with pytest.raises(ValueError, match="Unknown frequency"):
        build_frequency("yearly", None, None)


@pytest.mark.parametrize("args, message", [
    ((None, None, None), "missing"),
    (("daily", ["mon"], None), "ambiguous"),
    ((None, ["funday"], None), "Unknown weekday"),
    ((None, None, 32), "1-31"),
])
def test_build_frequency_rejects(args, message):
    with pytest.raises(ValueError, match=message):
        build_frequency(*args)


def test_describe_frequency():
    assert describe_frequency("0 0 0 * * 0,1,4") == "every mon, thu, sun"
    assert describe_frequency("MONTHLY:LAST") == "monthly on the last day"
    assert describe_frequency("MONTHLY:3") == "monthly on day 3"
    assert describe_frequency("WEEKLY") == "weekly"
