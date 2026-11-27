"""Event and global event parameters.

This file describes events and some common attributes that events may have.
"""

import logging
from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Self

from chronicle.argument import Arguments
from chronicle.errors import (
    ChronicleArgumentError,
    ChronicleObjectNotFoundError,
    SourceLocation,
)
from chronicle.keys import format_value
from chronicle.objects.core import Objects, Place, camel_to_snake
from chronicle.summary.core import Summary
from chronicle.time import Time, Timedelta
from chronicle.value import Interval, Recurrence, Tags
from chronicle.vim import get_event_syntax

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

logger: logging.Logger = logging.getLogger(__name__)


@dataclass
class Event:
    """Any event happened at some point or during some period in time.

    This includes events such as reading, running, playing, as well as
    conditions, such as current body temperature, heart rate, being at some
    place or taking some kind of transportation.
    """

    time: Time
    """Point in time or time span when event is occurred."""

    source: Any
    """Source was used to create this event."""

    is_task: bool = False
    """Whether the event is a task."""

    is_planned: bool = False
    """Whether the event didn't happen (planned event)."""

    tags: set[str] = field(default_factory=set)
    """Arbitrary user tag set for an event."""

    comment: str | None = None
    """Free-form comment: text after ` -- ` in the event command."""

    recurrence: Recurrence | None = None
    """How often the task or the planned event repeats: `every: 1d`."""

    fields: dict[str, Any] = field(default_factory=dict)
    """Values of user-defined keys, see `chronicle.keys`."""

    place: Place | None = None
    """Place where the event occurred: `at @home`."""

    location: SourceLocation | None = field(
        default=None, compare=False, repr=False
    )
    """Location of the record in a Chronicle file, if the event is loaded from
    one."""

    def __post_init__(self) -> None:
        assert self.time

    arguments: ClassVar[Arguments] = (
        Arguments(["event"], "event")
        .add_class_argument("tags", Tags)
        .add_object_argument("place", Place)
    )

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Make every event class accept a place, e.g. `at @home`."""
        super().__init_subclass__(**kwargs)
        arguments: Arguments | None = cls.__dict__.get("arguments")
        if arguments and all(x.key != "place" for x in arguments.arguments):
            arguments.add_object_argument("place", Place)

    check_duplicates: ClassVar[bool] = True
    """Whether two events of this type with the same main argument cannot
    happen at the same time.  See `chronicle.duplicates`."""

    duplicate_keys: ClassVar[tuple[str, ...]] = ()
    """Arguments that distinguish events of the same type with the same main
    argument at the same time, e.g. episodes watched in one session.  See
    `chronicle.duplicates`."""

    @classmethod
    def parse_command(
        cls,
        time: Time,
        command: str,
        tokens: list[str],
        objects: Objects,
        path: Path | None = None,
        line_number: int | None = None,
    ) -> Self:
        """Create an event from a command."""

        arguments: Arguments = cls.arguments
        try:
            parsed = arguments.parse(tokens, objects)
        except ChronicleArgumentError as error:
            message: str = f"Cannot parse command `{command}`."
            raise ChronicleArgumentError(message) from error
        except ChronicleObjectNotFoundError as error:
            message = (
                f"Object with id `{error.object_id}` not found, needed to "
                f"parse `{cls.__name__}` from command `{command}`"
            )
            if path:
                message += f" in `{path}`"
            if line_number is not None:
                message += f":{line_number + 1}"
            message += "."
            raise ChronicleObjectNotFoundError(message) from error
        try:
            return cls(time=time, source=(command, parsed), **parsed)
        except TypeError:
            logger.exception("Cannot construct class %s from %s.", cls, parsed)
            raise

    @classmethod
    def get_vim_syntax(cls) -> str:
        """Get syntax definition of the event in Vim format."""
        return get_event_syntax(cls)

    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        """Register event effect on summary."""

    def add_to_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        """Register event effect on summary, including effects of tags.

        Unlike `register_summary`, this method is not meant to be overridden.

        :param ratio: part of the event that falls into the summary period
        """
        self.register_summary(summary, ratio, is_main=is_main)
        if "major" in self.tags and (duration := self.get_duration()):
            summary.register_major(duration * ratio)

    def to_string(self) -> str:
        """
        Get human-readable event text representation in English.

        :param objects: object information needed to fill data, because some
            events depend on objects and know solely about object identifier
        """
        return self.arguments.to_string(self)

    def to_html(self, objects: Objects, exclude: Collection[str] = ()) -> str:
        """Get HTML representation of an event.

        :param exclude: keys of arguments not to show, e.g. `tags`
        """
        return self.arguments.to_html(objects, self, exclude)

    def to_command(self) -> str:
        """Get command representation of an event, without time."""
        command: str = self.arguments.to_command(self)
        for name, value in self.fields.items():
            command += f" {name}: {format_value(value)}"
        if self.recurrence:
            command += " " + self.recurrence.to_command()
        if self.comment:
            command += f" -- {self.comment}"
        return command

    @classmethod
    def get_name(cls) -> str:
        """Get human-readable event name."""
        name: str = camel_to_snake(cls.__name__).replace("_", " ")
        return name.removesuffix(" event")

    def get_color(self) -> str:
        """Get color of an event."""

        if hasattr(self, "color"):
            color: str = getattr(self, "color")  # noqa: B009
            return color

        # Default event color is gray, to be seen on the white and on the black
        # background.
        return "#888888"

    def get_duration(self) -> float | None:
        """Get event duration in seconds.

        Duration may be implemented as `self.time.get_duration()` or
        `self.interval.get_duration()`, but it should be done explicitly.
        """
        if hasattr(self, "duration"):
            duration: Timedelta = getattr(self, "duration")  # noqa: B009
            if duration:
                return duration.total_seconds()

        if hasattr(self, "interval"):
            interval: Interval = getattr(self, "interval")  # noqa: B009
            if interval:
                return interval.get_duration()

        if not self.time.is_assumed:
            result: float | None = self.time.get_duration()
            if result:
                return result

        return None
