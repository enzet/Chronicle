"""Time utilities."""

import random
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

from collections.abc import Callable
from typing import ClassVar, Self

DELTA_PATTERN_TEXT: str = r"(\d+:)?\d?\d:\d\d"
DELTA_PATTERN_TEXT_GROUPS: str = r"((?P<h>\d+):)?(?P<m>\d?\d):(?P<s>\d\d)"
DELTA_PATTERN: re.Pattern = re.compile(DELTA_PATTERN_TEXT)
DELTA_PATTERN_GROUPS: re.Pattern = re.compile(DELTA_PATTERN_TEXT_GROUPS)
INTERVAL_PATTERN: re.Pattern = re.compile(
    rf"{DELTA_PATTERN_TEXT}/{DELTA_PATTERN_TEXT}"
)
MAX_MONTHS: int = 12
DAYS_PER_YEAR: int = 365


local_timezone = datetime.now().astimezone().tzinfo

START_TIME: datetime = datetime.now(local_timezone)
"""Moment Chronicle was started.  Open time spans of today, e.g. `13:00/`, are
treated as finished at this moment."""


@dataclass
class Context:
    """Context for time parsing."""

    current_date: datetime | None = None

    now: datetime | None = field(default_factory=lambda: START_TIME)
    """Current moment: end of today's open time spans, e.g. `13:00/`."""


@dataclass
class Moment:
    """Point in time with some certainty.

    For example,
      - `1912` means time period from 1 January 1912 to 1 January 1913,
      - `1912-01` means time period from 1 January 1912 to 1 February 1912.
      - `1912-01-01` means time period from 1 January 1912 00:00 to 2 January
        1912 00:00.
    """

    year: int | None = None
    month: int | None = None
    day: int | None = None
    hour: int | None = None
    minute: int | None = None
    second: float | None = None

    def __post_init__(self) -> None:
        self._lower = self._compute_lower()

    @classmethod
    def from_pseudo_edtf(cls, code: str) -> Self:
        """Create moment from pseudo EDTF code."""

        month: int | None = None
        day: int | None = None
        hour: int | None = None
        minute: int | None = None
        second: float | None = None

        if "T" in code:
            date, time = code.split("T")
            time_parts: list[str] = time.split(":")

            hour = int(time_parts[0])
            if len(time_parts) > 1:
                minute = int(time_parts[1])
            if len(time_parts) > 2:  # noqa: PLR2004
                second = float(time_parts[2])
        else:
            date = code

        date_parts: list[str] = date.split("-")

        year = int(date_parts[0])
        if len(date_parts) > 1:
            month = int(date_parts[1])
        if len(date_parts) > 2:  # noqa: PLR2004
            day = int(date_parts[2])

        return cls(year, month, day, hour, minute, second)

    @classmethod
    def from_string(cls, code: str, context: Context | None = None) -> Self:
        """Create moment from string representation."""

        month: int | None = None
        day: int | None = None
        hour: int | None = None
        minute: int | None = None
        second: float | None = None

        date_parts: list[str]

        if "T" in code:
            date, time = code.split("T")
            date_parts = date.split("-")

            year = int(date_parts[0])
            if len(date_parts) > 1:
                month = int(date_parts[1])
            if len(date_parts) > 2:  # noqa: PLR2004
                day = int(date_parts[2])
        elif ":" in code and context and context.current_date:
            time = code
            year = context.current_date.year
            month = context.current_date.month
            day = context.current_date.day
        else:
            time = None
            date_parts = code.split("-")
            year = int(date_parts[0])
            if len(date_parts) > 1:
                month = int(date_parts[1])
            if len(date_parts) > 2:  # noqa: PLR2004
                day = int(date_parts[2])

        if time:
            time_parts: list[str] = time.split(":")

            hour = int(time_parts[0])
            if len(time_parts) > 1:
                minute = int(time_parts[1])
            if len(time_parts) > 2:  # noqa: PLR2004
                second = float(time_parts[2])

        return cls(year, month, day, hour, minute, second)

    def get_lower(self) -> datetime | None:
        """Compute lower bound of the moment."""
        return self._lower

    def _compute_lower(self) -> datetime | None:
        """Compute lower bound of the moment."""

        if self.year is None:
            return None

        return datetime(
            year=self.year,
            month=self.month or 1,
            day=self.day or 1,
            hour=self.hour or 0,
            minute=self.minute or 0,
            second=int(self.second) if self.second is not None else 0,
            tzinfo=local_timezone,
        )

    def __lt__(self, other: object) -> bool:
        """Compare two moments."""

        if not isinstance(other, Moment):
            message: str = f"Cannot compare `{self}` with `{other}`."
            raise TypeError(message)

        if not (lower := self.get_lower()):
            return False

        if not (other_lower := other.get_lower()):
            return True

        return lower < other_lower

    def get_upper(self) -> datetime | None:
        """Compute upper bound of the moment."""

        if self.year is None:
            return None

        if self.month is None:
            return datetime(
                year=self.year + 1, month=1, day=1, tzinfo=local_timezone
            )

        if self.day is None:
            if self.month < MAX_MONTHS:
                return datetime(
                    year=self.year,
                    month=self.month + 1,
                    day=1,
                    tzinfo=local_timezone,
                )
            return datetime(
                year=self.year + 1, month=1, day=1, tzinfo=local_timezone
            )

        if not (lower := self.get_lower()):
            return None

        if self.hour is None:
            return lower + timedelta(days=1)

        if self.minute is None:
            return lower + timedelta(hours=1)

        if self.second is None:
            return lower + timedelta(minutes=1)

        return lower

    def to_pseudo_edtf(self) -> str:
        """Get string representation of the moment in EDTF format."""

        return (
            f"{self.year}"
            + (f"-{self.month:02d}" if self.month else "")
            + (f"-{self.day:02d}" if self.day else "")
            + (f"T{self.hour:02d}" if self.hour is not None else "")
            + (f":{self.minute:02d}" if self.minute is not None else "")
            + (f":{self.second:02d}" if self.second is not None else "")
        )

    def to_pseudo_edtf_time(self) -> str:
        """Get string representation of the moment in EDTF time format."""

        if self.hour is None:
            return (
                f"{self.year}"
                + (f"-{self.month:02d}" if self.month else "")
                + (f"-{self.day:02d}" if self.day else "")
            )
        return (
            (f"{self.hour:02d}" if self.hour is not None else "")
            + (f":{self.minute:02d}" if self.minute is not None else "")
            + (f":{self.second:02d}" if self.second is not None else "")
        )

    def to_string(self) -> str:
        """Get string representation of the moment."""

        return (
            f"{self.year}"
            + (f".{self.month:02d}" if self.month else "")
            + (f".{self.day:02d}" if self.day else "")
            + (f" {self.hour:02d}" if self.hour is not None else "")
            + (f":{self.minute:02d}" if self.minute is not None else "")
            + (f":{self.second:02d}" if self.second is not None else "")
        )

    def __repr__(self) -> str:
        return self.to_string()

    def __str__(self) -> str:
        return self.to_string()

    def __sub__(self, other: object) -> float:
        """Subtract two moments."""
        if not isinstance(other, Moment):
            message: str = f"Cannot subtract `{other}` from `{self}`."
            raise TypeError(message)
        lower: datetime | None = self.get_lower()
        other_lower: datetime | None = other.get_lower()
        if lower is None or other_lower is None:
            message = f"Cannot subtract `{other}` from `{self}`."
            raise TypeError(message)
        return (lower - other_lower).total_seconds()

    def __add__(self, other: object) -> datetime:
        """Add time delta to the moment."""
        if isinstance(other, timedelta) and (lower := self.get_lower()):
            return lower + other
        message: str = f"Cannot add `{other}` to `{self}`."
        raise TypeError(message)

    def get_random(self) -> datetime | None:
        """Get random moment between lower and upper bounds."""
        lower: datetime | None = self.get_lower()
        upper: datetime | None = self.get_upper()
        if lower is None or upper is None:
            return lower
        return lower + (upper - lower) * random.random()

    @classmethod
    def from_datetime(cls, date: datetime) -> Self:
        """Create moment from datetime."""
        return cls(
            date.year, date.month, date.day, date.hour, date.minute, date.second
        )


class MalformedTimeError(Exception):
    """Exception raised when time is malformed."""


@dataclass
class Timedelta:
    """Time delta, e.g. `45:00` or `1:52:00`."""

    delta: timedelta = timedelta()

    patterns: ClassVar[list[re.Pattern]] = [
        # Unknown values are marked with `?`, at least one value is known.
        re.compile(rf"(\?,)*{DELTA_PATTERN_TEXT}(,({DELTA_PATTERN_TEXT}|\?))*")
    ]

    extractors: ClassVar[list[Callable]] = [
        lambda groups: Timedelta.from_code(groups(0))
    ]

    def __sub__(self, other: object) -> Self:
        """Subtract two time deltas."""

        if not isinstance(other, Timedelta):
            message: str = f"Cannot subtract `{other}` from `{self}`."
            raise TypeError(message)

        return type(self)(self.delta - other.delta)

    def total_seconds(self) -> float:
        """Get total number of seconds."""

        return self.delta.total_seconds()

    @classmethod
    def from_code(cls, code: str) -> Self:
        """Create time delta from string encoding."""

        if "," in code:
            total: timedelta = timedelta()
            known_parts: int = 0
            parts: list[str] = code.split(",")
            for part in parts:
                if part != "?":
                    total += parse_delta(part)
                    known_parts += 1
            return cls.from_delta(total / known_parts * len(parts))

        return cls(parse_delta(code))

    @classmethod
    def from_delta(cls, delta: timedelta) -> Self:
        """Create time delta from timedelta."""
        return cls(delta)

    def to_json(self) -> str:
        """Get JSON representation of the time delta."""
        return format_delta(self.delta)

    def to_string(self) -> str:
        """Get string representation of the time delta."""
        return format_delta(self.delta)

    def to_command(self) -> str:
        """Get string representation of the time delta."""
        return format_delta(self.delta)


class Time:
    """Point in time or time span."""

    def __init__(self, code: str) -> None:
        self.start: Moment | None
        self.end: Moment | None

        self.start = self.end = None

        self.is_assumed: bool = False

        self.is_open: bool = False
        """Whether the end is not specified, but assumed to be the current
        moment, e.g. for `13:00/` of today.  Such time is written without the
        end."""

        if "/" in code:
            start, end = code.split("/")
            if start:
                self.start = Moment.from_pseudo_edtf(start)
            if end:
                self.end = Moment.from_pseudo_edtf(end)
        elif code:
            self.start = self.end = Moment.from_pseudo_edtf(code)

    def __lt__(self, other: "Time") -> bool:
        return self.get_lower() < other.get_lower()

    @classmethod
    def from_moments(cls, start_moment: Moment, end_moment: Moment) -> Self:
        """Create time from two moments."""

        time: Self = cls("")
        time.start = start_moment
        time.end = end_moment
        return time

    @classmethod
    def from_moment(cls, moment: Moment) -> Self:
        """Create time from a moment."""

        time: Self = cls("")
        time.start = moment
        time.end = moment
        return time

    @classmethod
    def from_string(cls, code: str, context: Context | None = None) -> Self:
        """Create time from string."""

        time: Self = cls("")

        if "/" in code:
            start_, end_ = code.split("/")
            if start_:
                time.start = Moment.from_string(start_, context)
            if end_:
                time.end = Moment.from_string(end_, context)
            elif context and context.now:
                time.close(context.now)
            return time

        time.start = time.end = Moment.from_string(code, context)

        return time

    def close(self, now: datetime) -> None:
        """Treat open time span of today as finished now.

        E.g. `13:00/` is treated as `13:00/14:00` if now is 14:00.  Time spans
        of other days, without hours, or starting in the future stay open.
        """
        if (
            self.start is None
            or self.end is not None
            or self.start.hour is None
        ):
            return
        start: datetime | None = self.start.get_lower()
        if start is None or start.date() != now.date() or start > now:
            return
        self.end = Moment(now.year, now.month, now.day, now.hour, now.minute)
        self.is_open = True

    def __str__(self) -> str:
        return self.to_pseudo_edtf()

    def to_pseudo_edtf(self) -> str:
        """Get string representation of the time in EDTF format."""

        if self.start and self.start == self.end:
            return self.start.to_pseudo_edtf()
        return (
            (self.start.to_pseudo_edtf() if self.start else "")
            + "/"
            + (
                self.end.to_pseudo_edtf()
                if self.end and not self.is_open
                else ""
            )
        )

    def to_string(self) -> str:
        """Get string representation of the time."""

        if self.start and self.start == self.end:
            return self.start.to_string()

        return (
            (self.start.to_string() if self.start else "")
            + " - "
            + (self.end.to_string() if self.end else "")
        )

    def __repr__(self) -> str:
        return self.to_string()

    def to_pseudo_edtf_time(self) -> str:
        """Get string representation of the time in EDTF time format."""

        if self.start and self.start == self.end:
            return self.start.to_pseudo_edtf_time()

        return (
            (self.start.to_pseudo_edtf_time() if self.start else "")
            + "/"
            + (
                self.end.to_pseudo_edtf_time()
                if self.end and not self.is_open
                else ""
            )
        )

    def has_hours(self) -> bool:
        """Check whether both bounds are known with at least hour precision.

        E.g. `2000-01-01/2001-01-01` is a vague period, while
        `2000-01-01T10:00/2000-01-01T11:00` is a precise one.
        """
        return (
            self.start is not None
            and self.end is not None
            and self.start.hour is not None
            and self.end.hour is not None
        )

    def get_duration(self) -> float | None:
        """Get duration of the time."""

        if not self.start or not self.end:
            return 0  # TODO(enzet): fix.

        if self.start == self.end:
            return 0

        return self.end - self.start

    def get_lower(self) -> datetime:
        """Get lower bound of the time."""

        if self.start and (lower := self.start.get_lower()):
            return lower
        if self.end and (lower := self.end.get_lower()):
            return lower

        raise MalformedTimeError

    def get_upper(self) -> datetime:
        """Get upper bound of the time."""

        if self.end and (upper := self.end.get_upper()):
            return upper
        if self.start and (upper := self.start.get_upper()):
            return upper

        raise MalformedTimeError

    def get_moment(self) -> datetime:
        """Get moment of the time: one of the bounds, or middle point."""

        if (
            self.start
            and self.end
            and (start := self.start.get_lower())
            and (end := self.end.get_lower())
        ):
            return start + (end - start) / 2
        if self.start and (moment := self.start.get_lower()):
            return moment
        if self.end and (moment := self.end.get_lower()):
            return moment

        raise MalformedTimeError

    def get_random(self) -> datetime:
        """Get random moment from the time."""

        if (
            self.start
            and self.end
            and (start := self.start.get_lower())
            and (end := self.end.get_lower())
        ):
            return start + (end - start) * random.random()
        if self.start and (moment := self.start.get_random()):
            return moment
        if self.end and (moment := self.end.get_random()):
            return moment

        raise MalformedTimeError


def parse_delta(string_delta: str) -> timedelta:
    """Parse time delta from a string representation."""

    if string_delta.count(":") == 2:  # noqa: PLR2004
        hour, minute, second = (int(x) for x in string_delta.split(":"))
    elif string_delta.count(":") == 1:
        hour = 0
        minute, second = (int(x) for x in string_delta.split(":"))
    else:
        raise MalformedTimeError(string_delta)

    return timedelta(seconds=hour * 3600 + minute * 60 + second)


def format_delta(delta: timedelta) -> str:
    """Get string representation of a time delta.

    Format is `MM:SS` if number of hours is zero, otherwise `HH:MM:SS`. Hours
    are not zero-prefixed.
    """

    seconds: float = delta.total_seconds()
    minutes, seconds = int(seconds // 60), int(seconds % 60)
    hours, minutes = int(minutes // 60), int(minutes % 60)

    if hours:
        return f"{hours}:{minutes:02}:{seconds:02}"
    return f"{minutes:02}:{seconds:02}"


def humanize_delta(delta: timedelta) -> str:
    """Get human-readable representation of a time delta."""

    if delta.days > DAYS_PER_YEAR * 2:
        return f"{delta.days // DAYS_PER_YEAR} years"
    if delta.days > DAYS_PER_YEAR:
        return "1 year"
    return f"{delta.days} days"


def start_of_day(time: datetime) -> datetime:
    """Get start of the day."""

    return datetime(
        year=time.year, month=time.month, day=time.day, tzinfo=local_timezone
    )


def start_of_month(time: datetime) -> datetime:
    """Get start of the month."""

    return datetime(
        year=time.year, month=time.month, day=1, tzinfo=local_timezone
    )


def start_of_year(time: datetime) -> datetime:
    """Get start of the year."""

    return datetime(year=time.year, month=1, day=1, tzinfo=local_timezone)
