"""Harvest data from Strava."""

import argparse
import csv
import io
import logging
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import ClassVar, override

from chronicle.duplicates import ActivityDuplicateDetector, DuplicateDetector
from chronicle.event.sport import (
    CyclingEvent,
    HikeEvent,
    MoveEvent,
    RunEvent,
    SportEvent,
    SwimEvent,
    WalkEvent,
)
from chronicle.harvest.core import Importer, ImportManager
from chronicle.time import Moment, Time, Timedelta, local_timezone
from chronicle.timeline import Timeline

logger: logging.Logger = logging.getLogger(__name__)

ACTIVITIES_FILE_NAME: str = "activities.csv"
"""Name of the activity table inside the Strava export archive."""

DATE_FORMAT: str = "%b %d, %Y, %I:%M:%S %p"
"""Format of the `Activity Date` column, e.g. `Nov 23, 2026, 12:24:02 PM`."""

MOVE_EVENT_CLASSES: dict[str, type[MoveEvent]] = {
    "Run": RunEvent,
    "TrailRun": RunEvent,
    "Trail Run": RunEvent,
    "VirtualRun": RunEvent,
    "Virtual Run": RunEvent,
    "Walk": WalkEvent,
    "Hike": HikeEvent,
    "Swim": SwimEvent,
}
"""Strava activity types mapped to moving events."""

SPORT_EVENT_CLASSES: dict[str, type[SportEvent]] = {
    "Ride": CyclingEvent,
    "VirtualRide": CyclingEvent,
    "Virtual Ride": CyclingEvent,
    "E-Bike Ride": CyclingEvent,
}
"""Strava activity types mapped to sport events without distance."""


class StravaImportManager(ImportManager):
    """Manager for Strava import."""

    @staticmethod
    @override
    def add_argument(parser: argparse._ArgumentGroup) -> None:
        parser.add_argument(
            "--import-strava",
            help=(
                "import activities from Strava bulk export (ZIP archive or "
                f"`{ACTIVITIES_FILE_NAME}`)"
            ),
            metavar="<path>",
        )

    @staticmethod
    @override
    def process_arguments(
        arguments: argparse.Namespace, timeline: Timeline
    ) -> None:
        if arguments.import_strava:
            StravaImporter(Path(arguments.import_strava)).import_into(timeline)


def _get_float(row: list[str], index: int) -> float | None:
    """Get float value of the cell or `None` if it is empty."""
    value: str = row[index].strip()
    return float(value) if value else None


@dataclass
class StravaImporter(Importer):
    """Importer for Strava bulk export.

    Strava: https://www.strava.com. Bulk export may be requested in
    Settings → My Account → Download or Delete Your Account → Request Your
    Archive.
    """

    path: Path
    """Path to the export ZIP archive or to the extracted `activities.csv`."""

    duplicate_detector: ClassVar[type[DuplicateDetector]] = (
        ActivityDuplicateDetector
    )

    def _read_rows(self) -> list[list[str]]:
        if zipfile.is_zipfile(self.path):
            with (
                zipfile.ZipFile(self.path) as archive,
                archive.open(ACTIVITIES_FILE_NAME) as input_file,
            ):
                text: str = io.TextIOWrapper(
                    input_file, encoding="utf-8"
                ).read()
        else:
            text = self.path.read_text(encoding="utf-8")
        return list(csv.reader(io.StringIO(text)))

    @override
    def import_data(self, timeline: Timeline) -> None:
        rows: list[list[str]] = self._read_rows()
        if not rows:
            return
        header: list[str] = rows[0]

        def index(name: str, occurrence: int = 0) -> int:
            """Get index of the column.

            Some columns (e.g. `Distance`, `Elapsed Time`) appear twice: the
            first is the formatted value (distance in kilometers), the second
            is the raw value (distance in meters).
            """
            indices: list[int] = [
                i for i, column in enumerate(header) if column == name
            ]
            return indices[min(occurrence, len(indices) - 1)]

        date_index: int = index("Activity Date")
        type_index: int = index("Activity Type")
        elapsed_index: int = index("Elapsed Time", 1)
        moving_index: int = index("Moving Time")
        distance_index: int = index("Distance", 1)
        calories_index: int = index("Calories")

        skipped: Counter[str] = Counter()
        empty: int = 0

        for row in rows[1:]:
            activity_type: str = row[type_index]
            event_class: type[SportEvent] | None = MOVE_EVENT_CLASSES.get(
                activity_type
            ) or SPORT_EVENT_CLASSES.get(activity_type)
            if not event_class:
                skipped[activity_type] += 1
                continue

            # Strava exports dates in UTC.
            start: datetime = (
                datetime.strptime(row[date_index], DATE_FORMAT)
                .replace(tzinfo=UTC)
                .astimezone(local_timezone)
            )
            elapsed: float = _get_float(row, elapsed_index) or 0.0
            if not elapsed and not _get_float(row, distance_index):
                # Broken activity without elapsed time and distance.
                empty += 1
                continue
            time: Time = Time.from_moments(
                Moment.from_datetime(start),
                Moment.from_datetime(start + timedelta(seconds=elapsed)),
            )
            calories: float | None = _get_float(row, calories_index)

            if issubclass(event_class, MoveEvent):
                moving: float | None = _get_float(row, moving_index)
                event: SportEvent = event_class(
                    time=time,
                    source=row,
                    duration=(
                        Timedelta(delta=timedelta(seconds=moving))
                        if moving
                        else None
                    ),
                    distance=_get_float(row, distance_index),
                    kilocalories=calories,
                )
            else:
                event = event_class(time=time, source=row, energy=calories)

            timeline.events.append(event)

        if empty:
            logger.warning(
                "Skipped %d Strava activities without time and distance.",
                empty,
            )

        for activity_type, count in skipped.most_common():
            logger.warning(
                "Skipped %d Strava activities of type `%s`.",
                count,
                activity_type,
            )
