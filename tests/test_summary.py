"""Tests for the summary of timeline events."""

import pytest

from chronicle.timeline import CommandParser

HOUR: float = 3600.0


def test_major_time_is_accumulated() -> None:
    """Time of events tagged with `!major` is summed, others are skipped."""
    parser: CommandParser = CommandParser()
    parser.parse_commands(
        [
            "2026-10-28",
            '10:00/12:00 do "find an apartment" !major',
            '13:00/14:00 do "clean the room"',
            "15:00/15:30 program !major,fun",
        ]
    )
    assert parser.timeline.get_summary().major == pytest.approx(2.5 * HOUR)


def test_major_time_is_split_by_day() -> None:
    """Event crossing midnight adds its parts of time to both days."""
    parser: CommandParser = CommandParser()
    parser.parse_commands(
        ["2026-10-28", "23:00/2026-10-29T01:00 do pack !major"]
    )
    days = parser.timeline.get_events_by_day()
    assert [summary.major for _, _, summary in days] == pytest.approx(
        [HOUR, HOUR], abs=60
    )


def test_major_draw_time_span() -> None:
    """Time span of a draw event tagged with `!major` goes to the summary."""
    parser: CommandParser = CommandParser()
    parser.parse_commands(["2026-10-28", "13:00/14:00 draw sketch !major"])
    assert parser.timeline.get_summary().major == pytest.approx(HOUR)


def test_major_draw_duration_overrides_time_span() -> None:
    """Explicit duration of a draw event takes precedence over time span."""
    parser: CommandParser = CommandParser()
    parser.parse_commands(
        ["2026-10-28", "13:00/14:00 draw sketch 0:30:00 !major"]
    )
    assert parser.timeline.get_summary().major == pytest.approx(HOUR / 2)
