"""Tests for periods when metrics are tracked."""

from datetime import date

import pytest

from chronicle.view.dashboard import get_active_days, parse_periods


def test_parse_periods() -> None:
    """Periods are separated by `;`, sides may be open."""
    assert parse_periods("2026-01-01/2026-02-01;2026-03-12/") == [
        (date(2026, 1, 1), date(2026, 2, 1)),
        (date(2026, 3, 12), None),
    ]
    assert parse_periods("/2026-02-01") == [(None, date(2026, 2, 1))]


def test_parse_periods_without_separator() -> None:
    """Period without `/` is an error."""
    with pytest.raises(ValueError, match="start/end"):
        parse_periods("2026-03-12")


def test_active_days_skip_averaging_window() -> None:
    """Scores make sense one averaging window after the period start."""
    # Window of `alpha` 0.85 is about 7 days.
    active = get_active_days(
        parse_periods("2026-03-12/2026-03-25"), date(2026, 3, 10), 20, 0.85
    )
    days = [day for day, is_active in enumerate(active, start=10) if is_active]
    assert days == list(range(19, 26))
