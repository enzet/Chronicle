"""Tests for printing events back to commands and writing Chronicle files."""

from dataclasses import fields, is_dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest

from chronicle.objects.core import Object
from chronicle.time import Time
from chronicle.timeline import CommandParser
from chronicle.writer import write_chronicle

if TYPE_CHECKING:
    from chronicle.event.core import Event

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

DECLARATIONS: list[str] = [
    "video @x = X",
    "podcast @p = P",
    "book @b = B",
    "audiobook @a = @b",
    "service @netflix = Netflix",
    "service @podcasts = Podcasts",
    "service @s = S",
    "service @telegram = Telegram",
    "home @home = Home",
]

COMMANDS: list[str] = [
    "watch @x .en subs: ru s2 using @netflix e5 00:00/45:00 place: @home",
    'watch "Love at First Sight" .en',
    "watch @x episode: Pilot tt0103064 year: 1991",
    "podcast @p e3 using @podcasts x1.5",
    "audiobook @a 10/20% using @s x1.25 part: 3",
    "read @b .ru 10/20/300fip ~fiction",
    "read @b 5scr",
    "read @b .en 1/3x3p",
    "call to Alice camera using @telegram",
    "pay for rent 1540amd",
    "chin_ups 5,5,4",
    'clean "body, head" !morning',
    "walk 2400m 05:13/km 79kcal",
    "high_plank 0:31",
    "swim 25:00 1000m",
    "swim 30:00",
    "boxing 3x3:00",
    "boxing 2:00",
    "temperature 36.6C",
    "heart_rate 66bpm",
    "discuss plans with Alice",
    'stretch "bird dogs" 15',
    "metro @a/@b transit",
    "train 106 @a/@b c3 seat: 52",
    "weight 54.3kg",
    "eat banana carbs: 34 protein: 2 saturated_fat: 0.5"
    " dairy_saturated_fat: 0.1 fiber: 3 sugar: 18 added_sugar: 1 fe: 0.3"
    " vitamin_d: 0 vitamin_c: 10 vitamin_b12: 0 alcohol: 0 liquid: 100",
]


def normalize(value: Any) -> Any:
    """Get comparable representation of a value.

    Objects are represented by their identifiers.  Numbers are compared as
    floats.
    """
    if isinstance(value, Object):
        return ("object", type(value).__name__, value.id)
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, timedelta):
        return ("timedelta", value.total_seconds())
    if isinstance(value, (list, tuple)):
        return tuple(normalize(x) for x in value)
    if isinstance(value, (set, frozenset)):
        return ("set", tuple(sorted(repr(normalize(x)) for x in value)))
    if isinstance(value, Time):
        return (
            "time",
            normalize(value.start),
            normalize(value.end),
            value.is_assumed,
        )
    if is_dataclass(value) and not isinstance(value, type):
        return (
            type(value).__name__,
            tuple(
                (x.name, normalize(getattr(value, x.name)))
                for x in fields(value)
                if x.name != "source"
            ),
        )
    return repr(value)


def test_comment_is_kept() -> None:
    """Test that comment after event command is stored in the event."""
    parser: CommandParser = CommandParser()
    parser.parse_command("2020-01-01")
    parser.parse_command("10:00/11:00 sleep -- very  good -- night")
    event: Event = parser.timeline.events[0]
    assert event.comment == "very  good -- night"
    assert event.to_command() == "sleep -- very  good -- night"


def test_single_word_command() -> None:
    """Test that a known command without time and arguments is an event."""
    parser: CommandParser = CommandParser()
    parser.parse_command("2020-01-01")
    parser.parse_command("iron -- count: 12")
    event: Event = parser.timeline.events[0]
    assert event.comment == "count: 12"
    assert event.time.is_assumed


@pytest.mark.parametrize("command", COMMANDS)
def test_command_round_trip(command: str) -> None:
    """Test that printed event command is the same as the parsed one."""
    parser: CommandParser = CommandParser()
    for declaration in [*DECLARATIONS, "2020-01-01"]:
        parser.parse_command(declaration)
    parser.parse_command(f"10:00/11:00 {command}")
    event: Event = parser.timeline.events[0]
    assert event.to_command() == command
    parser.parse_command(f"10:00/11:00 {event.to_command()}")
    assert normalize(parser.timeline.events[1]) == normalize(event)


def test_write_chronicle_round_trip() -> None:
    """Test that written file is parsed into the same objects and events."""
    parser: CommandParser = CommandParser()
    parser.parse_commands(
        [
            *DECLARATIONS,
            "2020-01-01",
            *(f"10:00/11:00 {command}" for command in COMMANDS),
            "23:30/01:00 sleep",
            "2020-01-02",
            "read @b 5scr",
        ]
    )
    # Objects created implicitly from inline titles are not declared.
    declared: set[str] = {x.split()[1][1:] for x in DECLARATIONS}
    objects: list[Object] = [
        x for x in parser.timeline.objects.objects.values() if x.id in declared
    ]
    text: str = write_chronicle(objects, parser.timeline.events)

    written: CommandParser = CommandParser()
    written.parse_commands(text.split("\n"))
    assert sorted(
        repr(normalize(x)) for x in written.timeline.objects.objects.values()
    ) == sorted(
        repr(normalize(x)) for x in parser.timeline.objects.objects.values()
    )
    assert sorted(repr(normalize(x)) for x in written.timeline.events) == (
        sorted(repr(normalize(x)) for x in parser.timeline.events)
    )
