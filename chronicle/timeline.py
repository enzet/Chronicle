"""Timeline, containing events and objects."""

import bisect
import difflib
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from re import Pattern
from re import compile as re_compile
from typing import Any

from rich import box
from rich.table import Table

from chronicle.approximation import Approximation
from chronicle.errors import (
    ChronicleArgumentError,
    ChronicleError,
    ChronicleUnknownTypeError,
    ChronicleValueError,
    SourceLocation,
)
from chronicle.event.common import PayEvent, SleepEvent, WeightEvent
from chronicle.event.core import Event
from chronicle.event.place import PlaceEvent
from chronicle.event.sport import MoveEvent, SportEvent
from chronicle.event.transport import TransportEvent
from chronicle.keys import KEY_DECLARATION, extract_fields
from chronicle.objects.clothes import Clothes
from chronicle.objects.core import Medication, Objects, Thing
from chronicle.summary.core import Summary
from chronicle.time import (
    MAX_MONTHS,
    Context,
    MalformedTimeError,
    Time,
    humanize_delta,
)
from chronicle.tokens import (
    Quoted,
    join_lines,
    join_tokens,
    tokenize,
)
from chronicle.util import empty_filter
from chronicle.value import RECURRENCE_PREFIX, Recurrence

logger: logging.Logger = logging.getLogger(__name__)

PYDANTIC: bool = False
local_timezone = datetime.now().astimezone().tzinfo

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


DATE_PATTERN: Pattern = re_compile(
    r"(\d\d\d\d-\d\d-\d\d)( (Mo|Tu|We|Th|Fr|Sa|Su))?"
)


def type_to_class(type_id: str, ending: str) -> type[Event] | None:
    """Convert string event type into event class.

    E.g. `push_ups` into `PushUpsEvent`, or `_` into `StatusEvent`.
    """
    class_name: str
    if type_id == "_":
        class_name = "Status" + ending
    else:
        class_name = (
            "".join((x[0].upper() + x[1:]) for x in type_id.split("_")) + ending
        )

    if class_name in globals():
        type_: type = globals()[class_name]
        if issubclass(type_, Event):
            return type_

        logger.error("Class `%s` is not a subclass of `Event`.", class_name)
        return None

    logger.error("No such class: `%s`.", class_name)
    return None


class Timeline:
    """A collection of events and objects related to these events."""

    def __init__(self) -> None:
        self.events: list[Event] = []
        """List of events. May be unsorted."""

        self._weight_cache: list[tuple[datetime, float]] | None = None
        """Sorted (moment, weight) pairs, built lazily by get_weight."""

        self.tasks: list[Event] = []
        """Events planned with `>>>`, kept out of `events` and statistics."""

        self.objects: Objects = Objects()
        """Collection of event-related objects."""

        self.aliases: dict[str, str] = {}
        self.alias_locations: dict[str, str] = {}
        """Where aliases are declared, e.g. `data/2026.chr:12`."""
        """Aliases declared with `alias <name> = <expansion>` and used as
        `:<name>`.  They are shared by all files loaded into the timeline."""

        self.approximation: Approximation = Approximation()
        """Approximation of the timeline."""

        self.prefix_to_class: dict[str, type[Event]] = {}
        """Mapping from command prefixes to event classes."""

        classes: list = Event.__subclasses__()
        for class_ in classes:
            classes += class_.__subclasses__()

        for class_ in classes:
            for prefix in class_.arguments.prefixes:
                self.prefix_to_class[prefix] = class_

    def __len__(self) -> int:
        """Get number of events."""
        return len(self.events)

    def parse_event_command(
        self,
        command: str,
        tokens: list[str],
        context: Context | None = None,
        path: Path | None = None,
        line_number: int | None = None,
        *,
        is_task: bool = False,
        is_planned: bool = False,
        is_scheduled: bool = False,
        comment: str | None = None,
        location: SourceLocation | None = None,
    ) -> None:
        """Parse string command describing an event.

        :param command: the initial command
        :param tokens: tokens from the command
        :param context: parsing context (current date, etc.)
        :param is_task: whether the event is a task
        :param is_planned: whether the event didn't happen (planned event)
        :param is_scheduled: whether the event is planned with `>>>`: it is
            stored in `tasks` instead of `events`
        :param comment: text of the comment after the event command
        :param location: location of the record in a Chronicle file
        """
        if not command.strip():
            return

        time: Time | None
        prefix: str
        parameters: list[str]
        message: str

        try:
            time = Time.from_string(tokens[0], context)
            prefix = tokens[1]
            parameters = tokens[2:]
        except (AttributeError, ValueError, IndexError):
            # If we cannot parse time, we suppose time was not specified at all.
            time = None
            prefix = tokens[0]
            parameters = tokens[1:]

        if time is None:
            if context and context.current_date:
                start: datetime = context.current_date
                end: datetime = context.current_date + timedelta(days=1)
                time = Time.from_string(
                    f"{start.year}-{start.month}-{start.day}T00:00/"
                    f"{end.year}-{end.month}-{end.day}T00:00",
                    context,
                )
                time.is_assumed = True
            else:
                message = (
                    f"Not recognized as event or object: `{command}`, "
                    f"tokens: {tokens}. No time or context specified for event."
                )
                raise ChronicleValueError(message)

        if len(tokens) == 1 and prefix not in self.prefix_to_class:
            message = (
                f"Not recognized as event or object: `{command}`: not enough "
                f"words."
            )
            raise ChronicleValueError(
                message, token=prefix, label="expected event or object"
            )

        if prefix in self.prefix_to_class:
            class_: type[Event] = self.prefix_to_class[prefix]
            recurrence: Recurrence | None
            recurrence, parameters = extract_recurrence(parameters)
            fields: dict[str, Any]
            try:
                fields, parameters = extract_fields(
                    parameters, class_, prefix, self.objects
                )
            except ChronicleArgumentError as error:
                message = f"Cannot parse command `{command}`: {error}"
                raise ChronicleArgumentError(
                    message, token=error.token, label=error.label
                ) from error
            event: Event = class_.parse_command(
                time, command, parameters, self.objects, path, line_number
            )
            event.recurrence = recurrence
            event.fields = fields
            event.is_task = is_task
            event.is_planned = is_planned or is_scheduled
            event.comment = comment
            event.location = location
            if is_scheduled:
                self.tasks.append(event)
                return
            self.events.append(event)
            if isinstance(event, WeightEvent):
                self._weight_cache = None
        else:
            message = f"Unknown event type `{prefix}`."
            help_: str | None = None
            if close := difflib.get_close_matches(
                prefix, self.prefix_to_class, n=1
            ):
                help_ = f"did you mean `{close[0]}`?"
            raise ChronicleUnknownTypeError(message, prefix, help_)

    def get_commands(self) -> list[str]:
        """Get commands for objects and events of the whole timeline."""

        commands: list[str] = []

        commands += self.objects.get_commands()
        last_date: str | None = None
        for event in sorted(self.events, key=lambda x: x.time.get_moment()):
            try:
                date: str = event.time.get_moment().strftime("%Y-%m-%d")
                if last_date != date:
                    commands += ["", date, ""]
                commands.append(event.to_command())
                last_date = date
            except MalformedTimeError:
                logger.exception("Bad time for %s.", event)

        return commands

    @staticmethod
    def get_filter(
        from_date: datetime | None, to_date: datetime | None
    ) -> Callable[[Event], bool]:
        """Get filter for events."""

        if from_date and to_date:
            return lambda event: from_date <= event.time.get_moment() < to_date
        if from_date:
            return lambda event: from_date <= event.time.get_moment()
        if to_date:
            return lambda event: event.time.get_moment() < to_date
        return empty_filter

    def get_summary(self, filter_: Callable | None = None) -> Summary:
        """Get summary for events."""

        summary: Summary = Summary()
        summary.body_weight_kg = self.get_weight(datetime.now(local_timezone))

        for event in self.get_events(filter_=filter_):
            try:
                event.add_to_summary(summary)
            except Exception:
                logger.exception("Cannot register summary for `%s`.", event)
                raise

        return summary

    def get_weight(self, point: datetime) -> float | None:
        """Get the last recorded body weight at or before the given point."""
        if self._weight_cache is None:
            self._weight_cache = sorted(
                (e.time.get_moment(), e.mass.value)
                for e in self.events
                if isinstance(e, WeightEvent) and e.mass is not None
            )
        idx = bisect.bisect_right(self._weight_cache, (point, float("inf"))) - 1
        if idx < 0:
            return None
        return self._weight_cache[idx][1]

    def get_events(self, filter_: Callable | None = None) -> list[Event]:
        """Get events filtered by `filter_`."""
        if filter_ is None:
            return self.events
        return [event for event in self.events if filter_(event)]

    def get_events_by(
        self,
        get_first: Callable,
        get_next: Callable,
        filter_: Callable | None = None,
        *,
        include_planned: bool = False,
    ) -> list[tuple[datetime, list[Event], Summary]]:
        """Get events in chunks of time.

        :param get_first: function to get starting point
        :param get_next: function to get next point
        :param include_planned: count planned events (`[ ]` and `>>>`) as if
            they were done
        """
        filtered_events = self.get_events(filter_)
        if include_planned:
            filtered_events = filtered_events + [
                task for task in self.tasks if filter_ is None or filter_(task)
            ]

        if not filtered_events:
            return []

        min_time: datetime = min(x.time.get_lower() for x in filtered_events)
        max_time: datetime = max(x.time.get_upper() for x in filtered_events)

        start_point: datetime = get_first(min_time)
        end_point: datetime = get_next(get_first(max_time))
        length = (end_point - start_point).total_seconds()

        point: datetime = start_point
        points: list[tuple[datetime, datetime]] = []
        while point < max_time:
            next_point: datetime = get_next(point)
            points.append((point, next_point))
            point = next_point

        result_dict: dict[datetime, tuple[list[Event], Summary]] = {}
        for point_start, point_end in points:
            summary = Summary()
            summary.body_weight_kg = self.get_weight(point_end)
            result_dict[point_start] = ([], summary)

        for event in filtered_events:
            if event.is_planned and not include_planned:
                continue
            event_start: datetime = event.time.get_lower()
            left_index: int = int(
                (event_start - start_point).total_seconds()
                / length
                * len(points)
            )
            while points[left_index][1] < event_start:
                left_index += 1
            while points[left_index][0] > event_start and left_index > 0:
                left_index -= 1

            event_end: datetime = event.time.get_upper()
            right_index: int = int(
                (event_end - start_point).total_seconds() / length * len(points)
            )
            while points[right_index][1] < event_end:
                right_index += 1
            while points[right_index][0] > event_end and right_index > 0:
                right_index -= 1

            event_size = event_end - event_start

            if left_index == right_index:
                events, summary = result_dict[points[left_index][0]]
                event.add_to_summary(summary)
                events.append(event)
            else:
                events, summary = result_dict[points[left_index][0]]
                ratio = (points[left_index][1] - event_start) / (event_size)
                assert 0 <= ratio <= 1
                event.add_to_summary(summary, ratio)
                events.append(event)

                for index in range(left_index + 1, right_index):
                    events, summary = result_dict[points[index][0]]
                    ratio = (points[index][1] - points[index][0]) / (event_size)
                    assert 0 <= ratio <= 1
                    event.add_to_summary(summary, ratio, is_main=False)
                    events.append(event)

                events, summary = result_dict[points[right_index][0]]
                ratio = (event_end - points[right_index][0]) / (event_size)
                assert 0 <= ratio <= 1
                event.add_to_summary(summary, ratio, is_main=False)
                events.append(event)

        return [
            (point[0], result_dict[point[0]][0], result_dict[point[0]][1])
            for point in points
        ]

    def get_events_by_day(
        self, filter_: Callable | None = None, *, include_planned: bool = False
    ) -> list[tuple[datetime, list[Event], Summary]]:
        """Get events by day."""

        def get_first(point: datetime) -> datetime:
            return datetime(
                point.year, point.month, point.day, tzinfo=local_timezone
            )

        def get_next(point: datetime) -> datetime:
            return point + timedelta(days=1)

        return self.get_events_by(
            get_first, get_next, filter_, include_planned=include_planned
        )

    def get_events_by_week(
        self, filter_: Callable[[Event], bool] | None = None
    ) -> list[tuple[datetime, list[Event], Summary]]:
        """Get events by week."""

        def get_first(point: datetime) -> datetime:
            day_of_week = point.weekday()
            point = point - timedelta(days=day_of_week)
            return datetime(
                point.year, point.month, point.day, tzinfo=local_timezone
            )

        def get_next(point: datetime) -> datetime:
            return point + timedelta(days=7)

        return self.get_events_by(get_first, get_next, filter_)

    def get_events_by_month(
        self, filter_: Callable[[Event], bool] | None = None
    ) -> list[tuple[datetime, list[Event], Summary]]:
        """Get events by month."""

        def get_first(point: datetime) -> datetime:
            return datetime(point.year, point.month, 1, tzinfo=local_timezone)

        def get_next(point: datetime) -> datetime:
            if point.month == MAX_MONTHS:
                return datetime(point.year + 1, 1, 1, tzinfo=local_timezone)
            return datetime(
                point.year, point.month + 1, 1, tzinfo=local_timezone
            )

        return self.get_events_by(get_first, get_next, filter_)

    def get_events_by_period(
        self,
        period: str,
        filter_: Callable[[Event], bool] | None = None,
    ) -> list[tuple[datetime, list[Event], Summary]]:
        """Get events by period."""

        match period:
            case "day":
                return self.get_events_by_day(filter_)
            case "week":
                return self.get_events_by_week(filter_)
            case "month":
                return self.get_events_by_month(filter_)
            case "year":
                return self.get_events_by_year(filter_)
            case _:
                message: str = f"Unknown period: `{period}`."
                raise ValueError(message)

    def get_events_by_year(
        self, filter_: Callable[[Event], bool] | None = None
    ) -> list[tuple[datetime, list[Event], Summary]]:
        """Get events by year."""

        def get_first(point: datetime) -> datetime:
            return datetime(point.year, 1, 1, tzinfo=local_timezone)

        def get_next(point: datetime) -> datetime:
            return datetime(point.year + 1, 1, 1, tzinfo=local_timezone)

        return self.get_events_by(get_first, get_next, filter_)

    def get_expired(self) -> Table:
        """Get expired objects."""

        table: Table = Table(box=box.ROUNDED)
        table.add_column("Object")
        table.add_column("Expired in", justify="right")
        table.add_column("Temperature")

        objects: list[tuple[datetime, Medication]] = [
            (expired, x)
            for x in self.objects.objects.values()
            if isinstance(x, Medication)
            and x.expired is not None
            and (expired := x.expired.get_lower()) is not None
        ]
        for expired, object_ in sorted(objects, key=lambda x: x[0]):
            diff = expired - datetime.now(local_timezone)
            style = ""
            if object_.color:
                c = object_.color.hex
                if len(c) == 4:  # noqa: PLR2004
                    c = "#" + c[1] + c[1] + c[2] + c[2] + c[3] + c[3]
            if diff.total_seconds() > 0:
                if object_.retired:
                    style = "strike dim"
                delta = humanize_delta(diff)
            else:
                style = "red"
                if object_.retired:
                    style = "strike dim"
                delta = f"EXPIRED {humanize_delta(-diff)} ago"
            table.add_row(
                (f"[{c}]▄[/{c}] " if object_.color else "  ")
                + object_.to_string(),
                delta,
                object_.temperature,
                style=style,
            )

        return table

    def get_objects_html(self, image_directory: Path) -> str:
        """Get HTML for objects."""

        table: str = "<div class='object-container'>"

        for raw_id, object_ in self.objects.objects.items():
            if not isinstance(object_, Thing):
                continue
            if object_.expired:
                continue
            id_: str = raw_id
            if id_.startswith("@"):
                id_ = raw_id[1:]
            if "__" in id_:
                id_ = id_.split("__")[0]
            # text = f"<code style='font-size: 85%; color: #AAAAAA;'>
            # {id_}</code>"
            text = ""
            if object_.name:
                text += f"<span class='object-name'>{object_.name}</span>"
            if isinstance(object_, Clothes) and object_.art:
                text += (
                    "<br /><span style='font-size: 85%; color: #AAA;'>"
                    f"{object_.art}</span>"
                )
            if object_.link:
                link: str = object_.link
                for prefix in "https://", "http://", "www.":
                    link = link.removeprefix(prefix)
                link = link[: link.find("/")]
                text += (
                    "<br /><a style='font-size: 85%;' "
                    f"href='{object_.link}'>{link}</a>"
                )
            for extension in "png", "jpg", "jpeg", "webp":
                image: str = ""
                file_path: Path = image_directory / f"{id_}.{extension}"
                if file_path.is_file():
                    image = (
                        f"<img src='{file_path}'"
                        f" style='max-width: 100px; max-height: 100px;"
                        f"' />"
                    )
                    break
            table += (
                f"<div class='object'><div class='object-image'>{image}</div>"
                f"<div class='object-text'><p>{text}</p></div></div>"
            )

        return table + "</div>"

    def get_objects(self) -> Table:
        table: Table = Table(box=box.ROUNDED)
        table.add_column("Identifier")
        table.add_column("Object")

        for id_, object_ in self.objects.objects.items():
            if isinstance(object_, Thing):
                if object_.color:
                    c = object_.color.hex
                    if len(c) == 4:  # noqa: PLR2004
                        c = "#" + c[1] + c[1] + c[2] + c[2] + c[3] + c[3]
                table.add_row(
                    id_,
                    (f"[{c}]▄[/{c}] " if object_.color else "  ")
                    + str(object_.name),
                )

        return table

    def get_dishes(self) -> Table:
        table: Table = Table(box=box.ROUNDED)
        table.add_column("Dish")
        table.add_column("Times", justify="right")

        summary: Summary = self.get_summary()
        for dish, count in sorted(summary.dishes.items(), key=lambda x: -x[1]):
            table.add_row(dish, str(count))

        return table

    def print(self) -> None:
        for day, events, _summary in self.get_events_by_day():
            print()
            print(day)
            print()
            sorted_events = sorted(events, key=lambda x: x.time.get_lower())
            for event in sorted_events:
                print(event.to_string())

    def graph(self, filter_: Callable | None = None) -> None:
        import matplotlib.pyplot as plt

        filter_ = self.get_filter(
            datetime.now(local_timezone) - timedelta(days=30), None
        )

        i = 0
        for day, events, _summary in self.get_events_by_day(filter_):
            i += 1
            data: list[tuple[float, float, float, str]] = []
            for event in events:
                # Skip event with not defined time.
                if event.time.is_assumed:
                    continue

                if not event.time.start or event.time.start == event.time.end:
                    marker: str = "|"
                    if isinstance(event, SportEvent):
                        marker = "+"
                    elif isinstance(event, PayEvent):
                        marker = "1"

                    moment: datetime = event.time.get_moment()
                    plt.plot(
                        [moment.hour + moment.minute / 60],
                        [i],
                        marker,
                        color=event.get_color(),
                    )
                    continue

                width: float
                if isinstance(event, PlaceEvent):
                    width = 0.5
                elif isinstance(event, TransportEvent):
                    width = 0.3
                elif isinstance(event, MoveEvent):
                    width = 0.1
                elif isinstance(event, SleepEvent):
                    width = 0.3
                else:
                    width = 0.1

                lower: datetime = event.time.get_lower()
                upper: datetime = event.time.get_upper()

                upper = min(upper, day + timedelta(days=1))

                data.append(
                    (
                        lower.hour + lower.minute / 60,
                        ((upper - lower).total_seconds() / 60 - 1) / 60,
                        width,
                        event.get_color(),
                    )
                )
            plt.bar(
                x=[x[0] for x in data],
                height=[x[1] for x in data],
                width=[x[2] for x in data],
                color=[x[3] for x in data],
            )
        plt.show()


class CommandParser:
    """Parser of special Chronicle commands."""

    def __init__(
        self, timeline: Timeline | None = None, path: Path | None = None
    ) -> None:
        self.timeline: Timeline = (
            timeline if timeline is not None else Timeline()
        )
        self.path: Path | None = path
        self.context: Context = Context()
        self.aliases: dict[str, str] = self.timeline.aliases
        self.warn: Callable[[ChronicleError, int | None], None] = _log_warning
        """Handler of non-fatal problems: the error and the line number."""
        self.lines: list[str] | None = None
        """Lines of the parsed file, used to store locations of events."""

    def expand_aliases(self, tokens: list[str]) -> list[str]:
        """Replace every `:<name>` token with the tokens of its alias."""
        expanded: list[str] = []
        for token in tokens:
            if (
                not isinstance(token, Quoted)
                and token.startswith(":")
                and token[1:] in self.aliases
            ):
                expanded.extend(tokenize(self.aliases[token[1:]])[0])
            else:
                expanded.append(token)
        return expanded

    def parse_command(
        self, command: str, line_number: int | None = None
    ) -> None:
        """Parse special Chronicle command."""

        if not command.strip():
            # Skip empty command.
            return

        if command.strip().startswith("-- "):
            # Skip comments.
            return

        # The comment is stored in the event.
        tokens: list[str]
        comment: str | None
        tokens, comment = tokenize(command)
        if not tokens:
            return

        is_scheduled: bool = False
        if tokens[0] == ">>>":
            # Planned event, e.g. `>>> 18:00/19:00 walk`.
            is_scheduled = True
            tokens = tokens[1:]
            if not tokens:
                return

        if tokens[0] == KEY_DECLARATION:
            # Declaration of a user-defined key: `key mood = integer for feel`.
            self.timeline.objects.keys.declare(
                tokens,
                {
                    **self.timeline.prefix_to_class,
                    **self.timeline.objects.prefix_to_class,
                },
                self.timeline.objects.prefix_to_class.keys(),
            )
            return

        if tokens[0] == "alias" and len(tokens) >= 4 and tokens[2] == "=":  # noqa: PLR2004
            # Store alias definition: alias <name> = <expansion>
            name: str = tokens[1]
            expansion: str = join_tokens(tokens[3:])
            old: str | None = self.aliases.get(name)
            if old is not None and old != expansion:
                note: str = f"previous value is `{old}`"
                if previous := self.timeline.alias_locations.get(name):
                    note += f", declared at {previous}"
                self.warn(
                    ChronicleError(
                        f"Alias `{name}` is redeclared.",
                        token=name,
                        label="redeclared",
                        note=note,
                    ),
                    line_number,
                )
            self.aliases[name] = expansion
            if self.path is not None and line_number is not None:
                self.timeline.alias_locations[name] = (
                    f"{self.path}:{line_number + 1}"
                )
            return

        # Expand alias usage: any :name token is replaced by its alias body.
        expanded: list[str] = self.expand_aliases(tokens)
        if expanded != tokens:
            tokens = expanded
            command = join_tokens(tokens)

        if len(tokens) >= 3 and tokens[2] == "=":  # noqa: PLR2004
            # Parse object.
            self.timeline.objects.parse_command(command, tokens)
            return

        if len(tokens) == 1 and (matcher := DATE_PATTERN.fullmatch(tokens[0])):
            # Parse date setter.
            self.context.current_date = datetime.strptime(
                matcher.group(1), "%Y-%m-%d"
            )
            return

        is_task: bool = False
        is_planned: bool = False
        parameters: list[str] = tokens
        task_prefixes: list[str] = ["[x]", "[-]", "[/]"]

        if (tokens and tokens[0] in task_prefixes) or (
            len(tokens) > 1 and tokens[0] == "[" and tokens[1] == "]"
        ):
            # Parse task (planned event).
            is_task = True
            if len(tokens) > 1 and tokens[0] == "[" and tokens[1] == "]":
                is_planned = True
            if len(tokens) > 1:
                if tokens[0] in task_prefixes:
                    parameters = tokens[1:]
                else:
                    parameters = tokens[2:]
                if parameters and parameters[0] in ["<!>", "<.>", "<*>"]:
                    parameters = parameters[1:]

        # Parse event.
        try:
            self.timeline.parse_event_command(
                command,
                parameters,
                self.context,
                is_task=is_task,
                is_planned=is_planned,
                is_scheduled=is_scheduled,
                path=self.path,
                line_number=line_number,
                comment=comment,
                location=(
                    SourceLocation(self.path, line_number, self.lines)
                    if self.path is not None
                    and self.lines is not None
                    and line_number is not None
                    else None
                ),
            )
        except ChronicleError as error:
            if not is_scheduled:
                raise
            # Plans may be rough notes: they should not break loading.
            self.warn(error, line_number)

    def parse_commands(self, commands: list[str]) -> None:
        r"""Parse lines of commands, joining lines continued with `\`."""
        for line_number, command in join_lines(commands):
            self.parse_command(command, line_number)


def extract_recurrence(
    tokens: list[str],
) -> tuple[Recurrence | None, list[str]]:
    """Extract `every: <code>` from event arguments.

    Any event may repeat, so recurrence is not an argument of event classes.

    :return: recurrence and the rest of the tokens
    """
    recurrence: Recurrence | None = None
    rest: list[str] = []
    message: str
    index: int = 0

    while index < len(tokens):
        token: str = tokens[index]
        if isinstance(token, Quoted):
            rest.append(token)
        elif token == RECURRENCE_PREFIX:
            if index + 1 >= len(tokens):
                message = f"No value after `{token}`."
                raise ChronicleArgumentError(
                    message, token=token, label="expected value"
                )
            if recurrence is not None:
                message = f"Recurrence is specified twice in `{tokens}`."
                raise ChronicleArgumentError(
                    message, token=token, label="second recurrence"
                )
            recurrence = Recurrence(str(tokens[index + 1]))
            index += 1
        elif token.startswith("!") and "every_" in token:
            message = (
                f"Recurrence tag `{token}` is not supported, use `every:`, "
                "e.g. `every: 1d`."
            )
            raise ChronicleArgumentError(
                message, token=token, label="use `every:`"
            )
        else:
            rest.append(token)
        index += 1

    return recurrence, rest


def load_file(timeline: Timeline, path: Path) -> None:
    """Load Chronicle (`.chr`) or vCard (`.vcf`) file into the timeline.

    Lines with unknown event types or references to unknown objects are
    skipped with a warning.
    """
    from chronicle.diagnostic import print_error
    from chronicle.errors import (
        ChronicleObjectNotFoundError,
    )

    if path.suffix == ".vcf":
        from chronicle.harvest.vcf import VcfImporter

        VcfImporter(path).import_data(timeline)
        return

    if path.suffix != ".chr":
        message: str = f"Unknown format of file `{path}`."
        raise ChronicleValueError(message)

    logger.info("Importing data from `%s`.", path)
    parser: CommandParser = CommandParser(timeline, path)

    def warn(error: ChronicleError, line_number: int | None) -> None:
        if line_number is not None:
            _set_location(error, path, lines, line_number)
        print_error(error, severity="warning")

    parser.warn = warn
    with path.open(encoding="utf-8") as input_file:
        lines: list[str] = [x.rstrip("\r\n") for x in input_file]
    parser.lines = lines
    for line_number, command in join_lines(lines, f"`{path}`"):
        try:
            parser.parse_command(command, line_number)
        except (
            ChronicleUnknownTypeError,
            ChronicleObjectNotFoundError,
        ) as error:
            _set_location(error, path, lines, line_number)
            print_error(error, severity="warning")
        except ChronicleError as error:
            _set_location(error, path, lines, line_number)
            raise


def _log_warning(error: ChronicleError, line_number: int | None) -> None:
    """Log non-fatal problem found while parsing commands."""

    if line_number is None:
        logger.warning("%s", error.message)
    else:
        logger.warning("Line %d: %s", line_number + 1, error.message)


def _set_location(
    error: ChronicleError, path: Path, lines: list[str], line_number: int
) -> None:
    """Store location of the record that caused the error."""

    SourceLocation(path, line_number, lines).apply(error)
