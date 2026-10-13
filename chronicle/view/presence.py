"""Days spent in cities and countries.

Presence is reconstructed from place events (`place @uk`) and transport events
(`flight @uk/@fr`).  After an event, the last known location is assumed to stay
the same until the next event that changes it.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from rich import box
from rich.table import Table

from chronicle.event.place import PlaceEvent
from chronicle.event.transport import TransportEvent
from chronicle.objects.core import (
    Airport,
    City,
    Country,
    Object,
    Objects,
)
from chronicle.time import MalformedTimeError, Time, local_timezone
from chronicle.timeline import Timeline

if TYPE_CHECKING:
    from argparse import Namespace

    from rich.console import Console

    from chronicle.event.core import Event

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"


@dataclass(frozen=True)
class Location:
    """City and country where the user is."""

    city: City | None = None
    country: Country | None = None

    @classmethod
    def from_place(cls, place: object) -> "Location | None":
        """Get location of a place, if its city or country is known."""

        if isinstance(place, Country):
            return cls(country=place)
        if isinstance(place, City):
            return cls(city=place, country=place.country)
        if isinstance(place, Airport) and place.city:
            return cls.from_place(place.city)
        return None


@dataclass
class Presence:
    """Days of presence in cities and countries.

    A day counts for a place if the user was there during any part of that day,
    so a travel day counts for both the origin and the destination.
    """

    cities: dict[str, set[date]] = field(default_factory=dict)
    """Days of presence for each city identifier."""

    countries: dict[str, set[date]] = field(default_factory=dict)
    """Days of presence for each country identifier."""

    unresolved: set[str] = field(default_factory=set)
    """Identifiers of transport places with unknown location.

    These are places that are not declared and airports without a city.
    """

    def add(self, location: Location, start: datetime, end: datetime) -> None:
        """Register presence at the location from start to end."""

        first: date = start.date()
        last: date = end.date()
        if end > start and end.time() == datetime.min.time():
            # The end is exactly midnight, the last day is not touched.
            last -= timedelta(days=1)

        days: list[date] = [
            first + timedelta(days=index)
            for index in range((last - first).days + 1)
        ]
        if location.city:
            self.cities.setdefault(location.city.id, set()).update(days)
        if location.country:
            self.countries.setdefault(location.country.id, set()).update(days)

    def filter_by_year(self, year: int) -> "Presence":
        """Get presence limited to the days of the year."""

        return Presence(
            {
                city: {day for day in days if day.year == year}
                for city, days in self.cities.items()
            },
            {
                country: {day for day in days if day.year == year}
                for country, days in self.countries.items()
            },
            self.unresolved,
        )


def get_bounds(time: Time) -> tuple[datetime, datetime]:
    """Get moments when the event started and ended.

    If the end is not known up to a day (e.g. `1997/2007` means some time
    between 1997 and 2007), the event is treated as instant.
    """
    start: datetime = time.get_lower()
    if (
        time.is_assumed
        or not time.end
        or time.end == time.start
        or time.end.day is None
        or not (end := time.end.get_lower())
        or end < start
    ):
        return start, start
    return start, end


class PresenceTracker:
    """Tracker of the user location through the timeline."""

    def __init__(self, objects: Objects) -> None:
        self.objects: Objects = objects
        self.presence: Presence = Presence()

        self.location: Location | None = None
        """Last known location."""

        self.since: datetime | None = None
        """Moment since the user is at the last known location."""

        self.transit: Location | None = None
        """Location of the last transit stop, it is not counted as visited."""

    def process(self, events: list["Event"], now: datetime) -> Presence:
        """Compute presence for events that started before now."""

        timed: list[tuple[datetime, datetime, Event]] = []
        for event in events:
            if event.is_planned or not isinstance(
                event, (PlaceEvent, TransportEvent)
            ):
                continue
            try:
                start, end = get_bounds(event.time)
            except MalformedTimeError:
                continue
            if start <= now:
                timed.append((start, min(end, now), event))

        # Sorting is stable, so events with the same time keep their order.
        for start, end, event in sorted(timed, key=lambda x: x[0]):
            if isinstance(event, TransportEvent):
                self._process_transport(event, start, end)
            elif isinstance(event, PlaceEvent) and (
                location := Location.from_place(event.place)
            ):
                self._move(location, start)

        self._leave(now)
        return self.presence

    def _leave(self, moment: datetime) -> None:
        """Register presence at the last known location up to the moment."""

        if self.location and self.since:
            self.presence.add(
                self.location, self.since, max(self.since, moment)
            )

    def _move(self, location: Location | None, moment: datetime) -> None:
        """Change the last known location."""

        self._leave(moment)
        self.location = location
        self.since = max(self.since, moment) if self.since else moment
        self.transit = None

    def _resolve(self, place_id: str) -> Location | None:
        """Get location of a place by its identifier."""

        place: Object | None = self.objects.objects.get(
            place_id.removeprefix("@")
        )
        location: Location | None = Location.from_place(place)
        if not location and (place is None or isinstance(place, Airport)):
            self.presence.unresolved.add(place_id.removeprefix("@"))
        return location

    def _process_transport(
        self, event: TransportEvent, start: datetime, end: datetime
    ) -> None:
        if not event.place_ids:
            return

        locations: list[Location | None] = [
            self._resolve(place_id) for place_id in event.place_ids
        ]
        origin: Location | None = locations[0]
        destination: Location | None = locations[-1]
        stops: list[Location | None] = locations[1:-1]

        # The user was at the origin at the moment of departure, unless it
        # was just a transit stop of the previous trip.
        if origin and origin != self.transit:
            self._move(origin, start)

        if event.is_transit:
            self._move(None, start)
            self.transit = destination
            return

        # Time of the trip is split evenly between the intermediate stops.
        for index, stop in enumerate(stops):
            if stop:
                self.presence.add(
                    stop,
                    start + (end - start) * index / len(stops),
                    start + (end - start) * (index + 1) / len(stops),
                )

        # If the destination is unknown (e.g. a cafe in the same city), the
        # last known location is kept.
        if destination:
            self._move(None, start)
            self._move(destination, end)


def get_presence(timeline: Timeline, now: datetime | None = None) -> Presence:
    """Get days of presence in cities and countries.

    :param now: moment up to which the last known location is extended
    """
    return PresenceTracker(timeline.objects).process(
        timeline.get_events(), now or datetime.now(local_timezone)
    )


def _get_table(
    title: str,
    columns: list[str],
    rows: list[tuple[list[str], set[date]]],
) -> Table:
    table: Table = Table(title=title, box=box.ROUNDED, title_justify="left")
    for column in columns:
        table.add_column(column)
    table.add_column("Days", justify="right")
    table.add_column("First")
    table.add_column("Last")

    for cells, days in sorted(rows, key=lambda x: (-len(x[1]), x[0])):
        if days:
            table.add_row(
                *cells, str(len(days)), str(min(days)), str(max(days))
            )
    return table


class PresenceViewer:
    """Viewer of days spent in cities and countries."""

    def __init__(self, timeline: Timeline) -> None:
        self.timeline: Timeline = timeline

    def _name(self, place_id: str) -> str:
        place: Object = self.timeline.objects.get_object(place_id)
        return getattr(place, "name", None) or place_id

    def process_command(
        self, console: "Console", arguments: "Namespace"
    ) -> None:
        """Print tables with days spent in countries and cities."""

        presence: Presence = get_presence(self.timeline)
        suffix: str = ""
        if arguments.year:
            presence = presence.filter_by_year(arguments.year)
            suffix = f" in {arguments.year}"

        objects: Objects = self.timeline.objects
        console.print(
            _get_table(
                "Days in countries" + suffix,
                ["Country"],
                [
                    ([self._name(id_)], days)
                    for id_, days in presence.countries.items()
                ],
            )
        )
        rows: list[tuple[list[str], set[date]]] = []
        for id_, days in presence.cities.items():
            country: Country | None = getattr(
                objects.get_object(id_), "country", None
            )
            rows.append(
                (
                    [
                        self._name(id_),
                        self._name(country.id) if country else "",
                    ],
                    days,
                )
            )
        console.print(
            _get_table("Days in cities" + suffix, ["City", "Country"], rows)
        )
        if presence.unresolved:
            console.print(
                "Transport places with unknown location: "
                + ", ".join(f"@{id_}" for id_ in sorted(presence.unresolved))
                + "."
            )
