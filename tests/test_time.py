"""Tests for time."""

from datetime import datetime, timedelta

from chronicle.time import (
    DELTA_PATTERN,
    INTERVAL_PATTERN,
    Context,
    Time,
    local_timezone,
    parse_delta,
)

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


def check(
    moment: datetime | None,
    year: int,
    month: int,
    day: int,
    hour: float,
    minute: float,
    second: float,
) -> None:
    """Check whether moment is correct."""

    assert moment
    assert moment.year == year
    assert moment.month == month
    assert moment.day == day
    assert moment.hour == hour
    assert moment.minute == minute
    assert moment.second == second


def test_delta_patterns() -> None:
    """Check whether delta patterns match right strings."""

    assert DELTA_PATTERN.match("0:00")
    assert DELTA_PATTERN.match("00:00")
    assert DELTA_PATTERN.match("0:00:00")
    assert DELTA_PATTERN.match("12:34")
    assert DELTA_PATTERN.match("1:23:45")
    assert DELTA_PATTERN.match("01:23:45")
    assert DELTA_PATTERN.match("101:23:45")
    # Minutes over 99 are ambiguous: `3:00:00` should be used, not `180:00`.
    assert not DELTA_PATTERN.fullmatch("180:00")


def test_interval_patterns() -> None:
    """Check whether interval patterns match right strings."""

    assert INTERVAL_PATTERN.match("2:00/3:00")
    assert INTERVAL_PATTERN.match("2:00/13:00")
    assert INTERVAL_PATTERN.match("02:00/3:00")
    assert INTERVAL_PATTERN.match("02:00/12:00")
    assert INTERVAL_PATTERN.match("02:00/2:12:00")
    assert INTERVAL_PATTERN.match("2:02:00/2:12:00")


def test_year() -> None:
    """Test particular year parsing."""

    time: Time = Time("2000")
    assert time.start
    assert time.start == time.end
    check(time.start.get_lower(), 2000, 1, 1, 0, 0, 0)
    check(time.start.get_upper(), 2001, 1, 1, 0, 0, 0)


def test_month() -> None:
    """Test particular month parsing."""

    time: Time = Time("2000-01")
    assert time.start
    assert time.start == time.end
    check(time.start.get_lower(), 2000, 1, 1, 0, 0, 0)
    check(time.start.get_upper(), 2000, 2, 1, 0, 0, 0)

    time = Time("2000-12")
    assert time.start
    assert time.start == time.end
    check(time.start.get_lower(), 2000, 12, 1, 0, 0, 0)
    check(time.start.get_upper(), 2001, 1, 1, 0, 0, 0)


def test_day() -> None:
    """Test particular day parsing."""

    time: Time = Time("2000-01-01")
    assert time.start
    assert time.start == time.end
    check(time.start.get_lower(), 2000, 1, 1, 0, 0, 0)
    check(time.start.get_upper(), 2000, 1, 2, 0, 0, 0)


def test_hour() -> None:
    """Test particular minute parsing."""

    time: Time = Time("2000-01-01T12")
    assert time.start
    assert time.start == time.end
    check(time.start.get_lower(), 2000, 1, 1, 12, 0, 0)
    check(time.start.get_upper(), 2000, 1, 1, 13, 0, 0)


def test_minute() -> None:
    """Test particular second parsing."""

    time: Time = Time("2000-01-01T12:10")
    assert time.start
    assert time.start == time.end
    check(time.start.get_lower(), 2000, 1, 1, 12, 10, 0)
    check(time.start.get_upper(), 2000, 1, 1, 12, 11, 0)


def test_second() -> None:
    """Test particular second parsing."""

    time: Time = Time("2000-01-01T12:10:20")

    assert time.start
    assert time.start == time.end

    check(time.start.get_lower(), 2000, 1, 1, 12, 10, 20)
    check(time.start.get_upper(), 2000, 1, 1, 12, 10, 20)


def test_parse_delta() -> None:
    """Test delta parsing with minutes and seconds."""

    assert parse_delta("00:00").seconds == 0
    assert parse_delta("0:00").seconds == 0
    assert parse_delta("10:00").seconds == 10 * 60


def test_parse_delta_with_hours() -> None:
    """Test delta parsing with hours, minutes, and seconds."""

    assert parse_delta("1:00:00").seconds == 60 * 60
    assert parse_delta("10:00:00").seconds == 10 * 60 * 60


NOW: datetime = datetime(2026, 11, 27, 14, 0, 30, tzinfo=local_timezone)


def test_open_time_span_of_today() -> None:
    """Test that open time span of today is treated as finished now."""

    time: Time = Time.from_string("13:00/", Context(current_date=NOW, now=NOW))

    assert time.get_duration() == timedelta(hours=1).total_seconds()
    assert time.is_open
    assert time.to_pseudo_edtf() == "2026-11-27T13:00/"


def test_open_time_span_of_other_day() -> None:
    """Test that open time span of not today is kept open."""

    context: Context = Context(
        current_date=datetime(2026, 11, 26, tzinfo=local_timezone), now=NOW
    )
    time: Time = Time.from_string("13:00/", context)

    assert time.end is None
    assert not time.is_open


def test_open_time_span_in_future() -> None:
    """Test that open time span starting after now is kept open."""

    time: Time = Time.from_string("15:00/", Context(current_date=NOW, now=NOW))

    assert time.end is None
