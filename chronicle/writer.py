"""Writer of events and objects into Chronicle (`.chr`) format."""

from collections.abc import Iterable
from dataclasses import fields
from datetime import date, datetime, timedelta

from chronicle.event.core import Event
from chronicle.keys import KeyDefinition
from chronicle.objects.core import Object
from chronicle.time import Moment, Time

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


def get_object_command(object_: Object) -> str:
    """Get object declaration command, e.g. `book @dune = Dune .en`."""
    command: str = object_.to_command()
    prefix: str = object_.arguments.prefixes[0]
    return f"{prefix} @{object_.id} = {command}".rstrip()


def get_day(time: Time) -> date:
    """Get the day the event should be written under."""
    moment: Moment | None = time.start or time.end
    if moment is None or moment.year is None:
        message: str = f"Time `{time}` has no bounds."
        raise ValueError(message)
    return date(moment.year, moment.month or 1, moment.day or 1)


def format_moment(moment: Moment, day: date) -> str:
    """Get moment representation relative to the current day.

    Moments of the current day are written as `HH:MM`, other moments are
    written in full, e.g. `2020-01-02T00:30` or `1994-01-01`.
    """
    if moment.hour is None:
        return moment.to_pseudo_edtf()
    if moment.second is not None:
        message: str = f"Seconds are not supported: `{moment}`."
        raise ValueError(message)
    if moment.minute is None:
        return moment.to_pseudo_edtf()
    if (moment.year, moment.month, moment.day) == (
        day.year,
        day.month,
        day.day,
    ):
        return f"{moment.hour:02d}:{moment.minute:02d}"
    return (
        f"{moment.year:04d}-{moment.month:02d}-{moment.day:02d}"
        f"T{moment.hour:02d}:{moment.minute:02d}"
    )


def is_whole_day(time: Time, day: date) -> bool:
    """Check whether time is the whole day assumed for events without time."""
    if not time.is_assumed or time.start is None or time.end is None:
        return False
    start: datetime | None = time.start.get_lower()
    end: datetime | None = time.end.get_lower()
    return (
        start is not None
        and end is not None
        and start.date() == day
        and start.time() == datetime.min.time()
        and end - start == timedelta(days=1)
    )


def format_time(time: Time, day: date) -> str | None:
    """Get time representation relative to the current day.

    :returns: `None` if the time is not specified (the whole day)
    """
    if is_whole_day(time, day):
        return None
    if time.start is not None and time.start == time.end:
        return format_moment(time.start, day)
    return (
        (format_moment(time.start, day) if time.start else "")
        + "/"
        + (
            format_moment(time.end, day)
            if time.end and not time.is_open
            else ""
        )
    )


def align_time(time: str | None) -> str:
    """Align time so that `/` of time intervals is in the same column.

    E.g. `    21:50/21:59`, `    16:20/     `, `         /14:25`, and
    `          23:27`.  Long moments (with dates) are not shortened.
    """
    if time is None:
        return " " * TIME_WIDTH
    if "/" in time:
        start, end = time.split("/")
        return f"{start:>5}/{end:<5}"
    return f"{time:>{TIME_WIDTH}}"


TIME_WIDTH: int = 11
"""Width of the time column: `HH:MM/HH:MM`."""


def format_event(event: Event, day: date) -> str:
    """Get event line under the day header.

    Task mark and time are aligned in columns, e.g.
    `[x] 20:36/21:23 draw @roentgen`.
    """
    mark: str = "   "
    if event.is_task:
        mark = "[ ]" if event.is_planned else "[x]"
    time: str = align_time(format_time(event.time, day))
    return f"{mark} {time} {event.to_command()}"


def get_references(object_: Object) -> list[Object]:
    """Get objects the object refers to, e.g. the book of an audiobook."""
    references: list[Object] = []
    for field in fields(object_):
        value: object = getattr(object_, field.name)
        values: list = value if isinstance(value, list) else [value]
        if isinstance(value, dict):
            values = list(value.values())
        references += [x for x in values if isinstance(x, Object)]
    return references


def sort_objects(objects: Iterable[Object]) -> list[Object]:
    """Sort objects by type and identifier, referenced objects go first."""
    result: list[Object] = []
    added: set[int] = set()
    to_sort: list[Object] = sorted(
        objects, key=lambda x: (x.arguments.prefixes[0], x.id)
    )
    in_set: set[int] = {id(x) for x in to_sort}

    def add(object_: Object) -> None:
        if id(object_) in added:
            return
        added.add(id(object_))
        for reference in get_references(object_):
            if id(reference) in in_set:
                add(reference)
        result.append(object_)

    for object_ in to_sort:
        add(object_)
    return result


def write_chronicle(
    objects: Iterable[Object],
    events: Iterable[Event],
    notes: Iterable[str] = (),
    header: str | None = None,
    keys: Iterable[KeyDefinition] = (),
) -> str:
    """Get Chronicle file text with objects and events.

    Keys and objects are declared first.  Events are sorted by time and
    grouped by days, each day starts with a date header.  Notes are written as
    comments.
    """
    lines: list[str] = []
    if header:
        lines += [f"-- {line}".rstrip() for line in header.split("\n")]
        lines.append("")

    key_lines: list[str] = [x.to_command() for x in keys]
    if key_lines:
        lines += [*key_lines, ""]

    object_lines: list[str] = [
        get_object_command(x) for x in sort_objects(objects)
    ]
    if object_lines:
        lines += [*object_lines, ""]

    note_lines: list[str] = [f"-- {note}" for note in notes]
    if note_lines:
        lines += [*note_lines, ""]

    indexed: list[tuple[date, int, Event]] = [
        (get_day(event.time), index, event)
        for index, event in enumerate(events)
    ]
    current_day: date | None = None
    for day, _, event in sorted(
        indexed, key=lambda x: (x[0], x[2].time.get_lower(), x[1])
    ):
        if day != current_day:
            if current_day is not None:
                lines.append("")
            lines += [day.isoformat(), ""]
            current_day = day
        lines.append(format_event(event, day))

    return "\n".join(lines) + "\n"
