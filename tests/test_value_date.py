"""Tests for date value type."""

from chronicle.objects.core import Person
from chronicle.timeline import CommandParser, Timeline
from chronicle.value import Date

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


def test_date_from_string_with_year() -> None:
    """`from_string` parses a full `yyyy-mm-dd` string."""
    result = Date.from_string("2022-03-15")
    assert isinstance(result, Date)
    assert result.year == 2022  # noqa: PLR2004
    assert result.month == 3  # noqa: PLR2004
    assert result.day == 15  # noqa: PLR2004


def test_date_from_string_without_year() -> None:
    """`from_string` parses `-mm-dd` string and leaves year as None."""
    result = Date.from_string("-01-20")
    assert isinstance(result, Date)
    assert result.year is None
    assert result.month == 1
    assert result.day == 20  # noqa: PLR2004


def test_date_from_string_december() -> None:
    """`from_string` parses December correctly."""
    result = Date.from_string("2000-12-31")
    assert result.year == 2000  # noqa: PLR2004
    assert result.month == 12  # noqa: PLR2004
    assert result.day == 31  # noqa: PLR2004


def test_date_from_string_month_day() -> None:
    """`from_string` parses `mm-dd` string and leaves year as None."""
    result = Date.from_string("12-13")
    assert result.year is None
    assert result.month == 12  # noqa: PLR2004
    assert result.day == 13  # noqa: PLR2004


def test_date_to_command() -> None:
    """Date is printed as `yyyy-mm-dd` or as `mm-dd` without year."""
    assert Date(day=7, month=5, year=1990).to_command() == "1990-05-07"
    assert Date(day=13, month=12).to_command() == "12-13"


def test_person_birthday_without_year() -> None:
    """Person birthday may be specified without year."""
    timeline: Timeline = Timeline()
    CommandParser(timeline).parse_command('person @alice = "Alice" 12-13')
    alice = timeline.objects.get_object("alice")
    assert isinstance(alice, Person)
    assert alice.birthday == Date(day=13, month=12)
    assert Person.arguments.to_command_parts(alice) == ["Alice", "12-13"]
