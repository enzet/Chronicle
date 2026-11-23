"""Detection of duplicate events.

Two events of the same type with the same main argument (e.g. `do "call
Alice"`, `clean body`) cannot happen at the same time. Time is compared only if
it is precise: hours and minutes of the start are specified explicitly.
Event types may add more distinguishing arguments with `duplicate_keys`, e.g.
season and episode for `watch`.
Event types that may repeat at the same time (e.g. `buy`) disable the check
with `check_duplicates`.

This rule is used both to verify loaded data and to skip imported events that
are already in the timeline. Importers of data, where the same activity may be
recorded differently (e.g. in different time zones), may use more tolerant
detectors, such as `ActivityDuplicateDetector`.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Hashable
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

from chronicle.errors import ChronicleError

if TYPE_CHECKING:
    from chronicle.argument import Argument
    from chronicle.event.core import Event
    from chronicle.time import Moment, Timedelta

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

PreciseStart = tuple[int, int, int, int, int]
"""Year, month, day, hour, and minute of the start."""

Key = tuple[type, tuple[Hashable, ...], PreciseStart]
"""Event type, values of the main argument and of additional key arguments
(see `Event.duplicate_keys`), and precise start."""


def get_precise_start(event: Event) -> PreciseStart | None:
    """Get start of the event if hours and minutes are specified."""
    start: Moment | None = event.time.start
    if (
        event.time.is_assumed
        or start is None
        or start.year is None
        or start.month is None
        or start.day is None
        or start.hour is None
        or start.minute is None
    ):
        return None
    return start.year, start.month, start.day, start.hour, start.minute


def get_date(event: Event) -> date | None:
    """Get date of the event start, if known."""
    start: Moment | None = event.time.start
    if (
        start is None
        or start.year is None
        or start.month is None
        or start.day is None
    ):
        return None
    return date(start.year, start.month, start.day)


def _to_hashable(value: Any) -> Hashable:
    """Get hashable representation of the argument value."""
    try:
        hash(value)
    except TypeError:
        # Mutable values, e.g. lists or not frozen dataclasses.
        return repr(value)
    return cast("Hashable", value)


def get_key_values(event: Event) -> tuple[Hashable, ...]:
    """Get values of the main argument and additional key arguments.

    Events without main argument have `None` as its value.
    """
    main: Argument | None = event.arguments.get_main_argument()
    keys: list[str | None] = [main.key if main else None]
    keys += event.duplicate_keys
    return tuple(
        _to_hashable(getattr(event, key, None) if key else None) for key in keys
    )


def get_key(event: Event) -> Key | None:
    """Get key of the event: same keys mean the same event.

    :return: key or `None` if the event has no precise start or its type is
        not checked for duplicates
    """
    if not event.check_duplicates:
        return None
    if (start := get_precise_start(event)) is None:
        return None
    return type(event), get_key_values(event), start


def find_simultaneous(events: list[Event]) -> list[tuple[Event, Event]]:
    """Find events with the same type, main argument, and precise start.

    Planned events are ignored, since they didn't happen.

    :return: pairs of the first event and its duplicate
    """
    first: dict[Key, Event] = {}
    result: list[tuple[Event, Event]] = []
    for event in events:
        if event.is_planned or (key := get_key(event)) is None:
            continue
        if key in first:
            result.append((first[key], event))
        else:
            first[key] = event
    return result


def check_simultaneous(events: list[Event]) -> list[ChronicleError]:
    """Get warnings for events of the same type with the same start."""
    errors: list[ChronicleError] = []
    for first, duplicate in find_simultaneous(events):
        note: str | None = (
            f"first recorded at {first.location}" if first.location else None
        )
        error: ChronicleError = ChronicleError(
            f"Two `{duplicate.arguments.command}` events at the same time.",
            note=note,
        )
        if duplicate.location:
            duplicate.location.apply(error)
        errors.append(error)
    return errors


class DuplicateDetector:
    """Detector of events that are already in the timeline.

    An event is a duplicate if there is an existing event of the same type with
    the same main argument and precise start.
    """

    def __init__(self, existing_events: list[Event]) -> None:
        self.keys: set[Key] = {
            key
            for event in existing_events
            if (key := get_key(event)) is not None
        }

    def is_duplicate(self, event: Event) -> bool:
        """Check whether the event is already in the timeline."""
        key: Key | None = get_key(event)
        return key is not None and key in self.keys


START_TOLERANCE: timedelta = timedelta(minutes=10)
"""Activities of the same type starting closer than this are duplicates."""

MAX_TIME_ZONE_SHIFT_HOURS: int = 3
"""Maximum whole-hour shift between start times of duplicate activities,
caused by different time zones."""

DISTANCE_RELATIVE_TOLERANCE: float = 0.03
"""Activities of the same type on the same day with distances differing by
less than this fraction are duplicates (if the existing one has no start
time)."""

DISTANCE_ABSOLUTE_TOLERANCE: float = 50.0
"""Minimal distance tolerance in meters for short activities."""

DURATION_TOLERANCE: timedelta = timedelta(seconds=10)
"""Activities of the same type on the same day with moving times differing by
less than this are duplicates (if the existing one has no start time)."""

SIMILARITY: float = 0.1
"""Relative difference of distance or moving time of similar activities."""


def _get_start(event: Event) -> datetime | None:
    """Get start of the event, if time of day is known.

    Events without explicit time (only under a date header) have assumed
    time spanning the whole day.
    """
    if (
        event.time.is_assumed
        or not (start := event.time.start)
        or start.hour is None
    ):
        return None
    return start.get_lower()


def _get_time_zone_shift(start: datetime, other: datetime) -> int | None:
    """Get whole-hour shift between two nearly the same start times.

    Services often store time in UTC, while Chronicle stores local time of the
    place where the activity happened, which may differ from the current time
    zone. So start times shifted by a whole number of hours may be the same.

    :return: shift in hours or `None` if start times are not the same
    """
    difference: timedelta = abs(start - other)
    hours: int = round(difference / timedelta(hours=1))
    if (
        hours <= MAX_TIME_ZONE_SHIFT_HOURS
        and abs(difference - timedelta(hours=hours)) <= START_TOLERANCE
    ):
        return hours
    return None


def _get_distance(event: Event) -> float | None:
    """Get distance of the event in meters, if known."""
    return getattr(event, "distance", None)


def _get_duration(event: Event) -> timedelta | None:
    """Get moving time of the event, if known."""
    duration: Timedelta | None = getattr(event, "duration", None)
    return duration.delta if duration else None


def _is_same_distance(distance: float, other: float) -> bool:
    """Check whether two distances in meters are nearly the same."""
    tolerance: float = max(
        DISTANCE_ABSOLUTE_TOLERANCE, DISTANCE_RELATIVE_TOLERANCE * other
    )
    return abs(distance - other) <= tolerance


def _is_similar(event: Event, other: Event) -> bool:
    """Check whether distance or moving time of events are similar.

    Events without comparable values are considered similar.
    """
    comparable: bool = False

    distance: float | None = _get_distance(event)
    other_distance: float | None = _get_distance(other)
    if distance and other_distance:
        comparable = True
        if abs(distance - other_distance) <= SIMILARITY * other_distance:
            return True

    duration: timedelta | None = _get_duration(event)
    other_duration: timedelta | None = _get_duration(other)
    if duration and other_duration:
        comparable = True
        if abs(duration - other_duration) <= SIMILARITY * other_duration:
            return True

    return not comparable


def _get_possible_dates(event: Event) -> set[date]:
    """Get dates the event may be recorded under in different time zones."""
    if (start := _get_start(event)) is None:
        event_date: date | None = get_date(event)
        return {event_date} if event_date else set()
    return {
        (start + timedelta(hours=hours)).date()
        for hours in range(
            -MAX_TIME_ZONE_SHIFT_HOURS, MAX_TIME_ZONE_SHIFT_HOURS + 1
        )
    }


class ActivityDuplicateDetector(DuplicateDetector):
    """Tolerant detector for activities recorded by trackers.

    The same activity may be recorded manually and by a tracker with slightly
    different start time, distance, and duration, and in a different time
    zone. An activity is a duplicate if there is an existing event of the same
    type

      - with nearly the same start time (or shifted by whole hours because of
        time zones, if distance or moving time is also similar), or
      - on the same day without start time but with nearly the same distance
        or moving time.
    """

    def __init__(self, existing_events: list[Event]) -> None:
        super().__init__(existing_events)
        self.by_date: defaultdict[tuple[type, date], list[Event]] = defaultdict(
            list
        )
        for event in existing_events:
            if event_date := get_date(event):
                self.by_date[type(event), event_date].append(event)

    def is_duplicate(self, event: Event) -> bool:
        if super().is_duplicate(event):
            return True

        dates: set[date] = _get_possible_dates(event)
        start: datetime | None = _get_start(event)
        return any(
            self._is_duplicate_of(event, start, existing)
            for event_date in dates
            for existing in self.by_date[type(event), event_date]
        )

    @staticmethod
    def _is_duplicate_of(
        event: Event, start: datetime | None, existing: Event
    ) -> bool:
        """Check whether the event is a duplicate of the existing one."""
        if (existing_start := _get_start(existing)) is not None:
            if start is None:
                return False
            shift: int | None = _get_time_zone_shift(start, existing_start)
            return shift == 0 or (
                shift is not None and _is_similar(event, existing)
            )

        distance: float | None = _get_distance(event)
        existing_distance: float | None = _get_distance(existing)
        if (
            distance is not None
            and existing_distance is not None
            and _is_same_distance(distance, existing_distance)
        ):
            return True

        duration: timedelta | None = _get_duration(event)
        existing_duration: timedelta | None = _get_duration(existing)
        return (
            duration is not None
            and existing_duration is not None
            and abs(duration - existing_duration) <= DURATION_TOLERANCE
        )
