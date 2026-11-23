"""Cumulative time spent watching, listening, and reading, by language."""

from collections import defaultdict
from datetime import datetime
from pathlib import Path

from chronicle.errors import ChronicleValueError
from chronicle.event.art import ListenEvent, ReadEvent, WatchEvent
from chronicle.event.core import Event
from chronicle.timeline import Timeline
from chronicle.value import Language

EVENT_CLASSES: dict[str, type[Event]] = {
    "watch": WatchEvent,
    "listen": ListenEvent,
    "read": ReadEvent,
}
"""Event kinds that can be shown, by command-line name."""

MAXIMUM_SPAN: float = 12 * 3600.0
"""Longest time span in seconds that is counted as a session duration.

Longer spans, e.g. `2004-05 watch @movie`, mean that the exact time is unknown,
not that watching lasted for a year.
"""


def get_hours(event: WatchEvent | ListenEvent | ReadEvent) -> float | None:
    """Get duration of the session in hours if it is known."""

    if event.duration is not None:
        return event.duration.total_seconds() / 3600
    if isinstance(event, WatchEvent | ListenEvent) and event.interval:
        return event.interval.get_duration() / 3600
    if not event.time.is_assumed:
        span: float | None = event.time.get_duration()
        if span and span <= MAXIMUM_SPAN:
            return span / 3600
    return None


def get_language(event: Event) -> Language | None:
    """Get language of a watch, listen, or read event if it is known."""

    if isinstance(event, ListenEvent):
        return event.get_language()
    if isinstance(event, WatchEvent):
        if event.language:
            return event.language
        if event.video and event.video.language:
            return event.video.language
        return None
    if isinstance(event, ReadEvent):
        try:
            return event.get_language()
        except ChronicleValueError:
            return None
    return None


class CumulativeViewer:
    """Viewer of cumulative hours of watching, listening, and reading."""

    def __init__(self, timeline: Timeline) -> None:
        self.timeline: Timeline = timeline

    def collect(
        self, kinds: list[str], year: int = 0
    ) -> dict[Language, list[tuple[datetime, float]]]:
        """Get cumulative hours by language.

        :param kinds: event kinds, keys of `EVENT_CLASSES`
        :param year: use only events of this year if not zero
        :returns: for every language, sorted list of (moment, total hours)
        """
        classes: tuple[type[Event], ...] = tuple(
            EVENT_CLASSES[kind] for kind in kinds
        )
        hours: dict[Language, list[tuple[datetime, float]]] = defaultdict(list)

        for event in self.timeline.events:
            if not isinstance(event, WatchEvent | ListenEvent | ReadEvent):
                continue
            if not isinstance(event, classes):
                continue
            moment: datetime = event.time.get_moment()
            if year and moment.year != year:
                continue
            value: float | None = get_hours(event)
            language: Language | None = get_language(event)
            if not value or language is None:
                continue
            hours[language].append((moment, value))

        result: dict[Language, list[tuple[datetime, float]]] = {}
        for language, values in hours.items():
            total: float = 0.0
            cumulative: list[tuple[datetime, float]] = []
            for moment, value in sorted(values, key=lambda x: x[0]):
                total += value
                cumulative.append((moment, total))
            result[language] = cumulative
        return result

    def plot(
        self,
        kinds: list[str],
        year: int = 0,
        margin: float = 0.0,
        path: Path | None = None,
    ) -> None:
        """Plot cumulative hours by language as step lines.

        :param kinds: event kinds, keys of `EVENT_CLASSES`
        :param year: use only events of this year if not zero
        :param margin: show only languages with more than this many hours
        :param path: file to save the plot to, show the plot if `None`
        """
        from matplotlib import pyplot as plt

        data: dict[Language, list[tuple[datetime, float]]] = self.collect(
            kinds, year
        )
        data = {
            language: values
            for language, values in data.items()
            if values[-1][1] > margin
        }
        if not data:
            return

        plt.rcParams["font.family"] = "SF Pro"
        plt.rcParams["font.size"] = 9
        for position in ("right", "top", "left", "bottom"):
            plt.rcParams[f"axes.spines.{position}"] = False
        for axis in ("x", "y"):
            plt.rcParams[f"{axis}tick.major.size"] = 0

        fig, ax = plt.subplots()
        for language, values in sorted(
            data.items(), key=lambda x: -x[1][-1][1]
        ):
            moments: list[datetime] = [moment for moment, _ in values]
            ax.step(
                moments,  # ty: ignore[invalid-argument-type]
                [total for _, total in values],
                where="post",
                color=language.get_color(),
                linewidth=1,
                label=f"{language.to_string()}: {values[-1][1]:.0f} h",
            )
        ax.set_ylim(bottom=0)
        ax.set_ylabel("hours")
        ax.grid(visible=True, which="both", axis="y", linewidth=0.2)
        ax.legend(loc="upper left")

        if path:
            fig.set_size_inches(14, 6)
            fig.savefig(path)
        else:
            plt.show()
