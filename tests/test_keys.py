"""Tests for user-defined keys of events and objects."""

import logging
from typing import TYPE_CHECKING

import pytest

from chronicle.errors import ChronicleError
from chronicle.event.core import Event
from chronicle.time import Moment, Timedelta
from chronicle.timeline import CommandParser, Timeline
from chronicle.writer import write_chronicle

if TYPE_CHECKING:
    from chronicle.objects.core import Object

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

DECLARATIONS: str = """
key mood = integer for sleep, walk
key focus = number for program
key bought = date for clothes
key rest = duration for walk
key size = text for clothes
key mentor = @person for learn
key note = text for any
person @alice = Alice
service @duolingo = Duolingo
project @x = X
"""


def parse(text: str) -> Timeline:
    """Parse text with declarations of keys."""
    parser: CommandParser = CommandParser()
    parser.parse_commands(f"{DECLARATIONS}\n2026-01-01\n{text}".split("\n"))
    return parser.timeline


def event(command: str) -> Event:
    """Parse one event."""
    return parse(command).events[0]


def test_typed_values() -> None:
    """Values are parsed according to the declared types."""
    assert event("walk 2km mood: 4 rest: 5:00").fields == {
        "mood": 4,
        "rest": Timedelta.from_code("5:00"),
    }
    assert event("program @x focus: 0.8").fields == {"focus": 0.8}


def test_reference() -> None:
    """Reference values are objects of the declared type."""
    timeline: Timeline = parse("learn ~language/de mentor: @alice")
    assert (
        timeline.events[0].fields["mentor"]
        is (timeline.objects.objects["alice"])
    )


def test_object_fields() -> None:
    """Objects may have declared keys, including keys for parent types."""
    timeline: Timeline = parse(
        'coat @coat = "Winter coat" size: XS bought: 2025-02-08 note: warm'
    )
    coat: Object = timeline.objects.objects["coat"]
    assert coat.fields == {
        "size": "XS",
        "bought": Moment.from_string("2025-02-08"),
        "note": "warm",
    }
    assert coat.to_command() == (
        '"Winter coat" size: XS bought: 2025-02-08 note: warm'
    )


@pytest.mark.parametrize(
    "command",
    [
        'walk 2000m mood: 4 note: "nice day" every: 1d -- comment',
        "learn ~language/de using @duolingo mentor: @alice",
        "sleep mood: 2",
    ],
)
def test_round_trip(command: str) -> None:
    """Declared keys are written back after built-in arguments."""
    assert event(command).to_command() == command


@pytest.mark.parametrize(
    ("command", "message"),
    [
        ("walk mod: 4", "did you mean `mood:`?"),
        ("eat soup protien: 2", "did you mean `protein:`?"),
        ("walk humor: 1", "key humor = <type> for walk"),
        ("eat soup mood: 1", "Unknown key `mood:` for `eat`"),
        ("walk mood: good", "should be integer"),
        ("walk mood: 1 mood: 2", "used twice"),
        ("walk mood:", "No value after `mood:`"),
        ("learn ~language/de mentor: @duolingo", "should be person"),
        ("learn ~language/de mentor: alice", "should be a reference"),
    ],
)
def test_wrong_keys(command: str, message: str) -> None:
    """Undeclared keys, typos, and wrong values are errors."""
    with pytest.raises(ChronicleError, match=message):
        event(command)


@pytest.mark.parametrize(
    ("declaration", "message"),
    [
        ("key mood = integer", "should look like"),
        ("key Mood = integer for walk", "lowercase"),
        ("key every = text for walk", "reserved"),
        ("key x = color for walk", "Unknown type"),
        ("key x = @unknown for walk", "Unknown type"),
        ("key x = text for walking", "`walking`"),
        ("key mood = text for walk", "already declared"),
        ("key note = text for walk", "already declared"),
    ],
)
def test_wrong_declarations(declaration: str, message: str) -> None:
    """Malformed declarations and repeated keys are errors."""
    with pytest.raises(ChronicleError, match=message):
        parse(declaration)


def test_declaration_shadows_built_in(caplog: pytest.LogCaptureFixture) -> None:
    """Declared key wins over a built-in argument, with a warning."""
    parser: CommandParser = CommandParser()
    with caplog.at_level(logging.WARNING):
        parser.parse_commands(
            ["key carbs = text for eat", "2026-01-01", "eat soup carbs: many"]
        )
    assert "shadows the built-in argument" in caplog.text
    eat: Event = parser.timeline.events[0]
    assert eat.fields == {"carbs": "many"}


def test_built_in_keys_are_not_affected() -> None:
    """Without declarations, built-in keys work as before."""
    assert not event("eat soup carbs: 20").fields


def test_write_chronicle() -> None:
    """Key declarations are written before objects that use them."""
    timeline: Timeline = parse("walk 2000m mood: 4")
    text: str = write_chronicle(
        timeline.objects.objects.values(),
        timeline.events,
        keys=timeline.objects.keys.definitions,
    )
    assert text.startswith(
        "key mood = integer for sleep, walk\nkey focus = number for program\n"
    )
    written: CommandParser = CommandParser()
    written.parse_commands(text.split("\n"))
    assert written.timeline.events[0].fields == {"mood": 4}
