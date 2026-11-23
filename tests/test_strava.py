"""Tests for Strava import."""

from datetime import UTC, datetime
from pathlib import Path

from chronicle.event.sport import (
    LongboardEvent,
    RunEvent,
    WalkEvent,
    WorkoutEvent,
)
from chronicle.harvest.strava import DATE_FORMAT, StravaImporter
from chronicle.time import local_timezone
from chronicle.timeline import Timeline, load_file

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

HEADER: str = (
    "Activity ID,Activity Date,Activity Name,Activity Type,Elapsed Time,"
    "Distance,Elapsed Time,Moving Time,Distance,Calories"
)


def to_strava_date(local: str) -> str:
    """Convert local time `YYYY-MM-DD HH:MM` to Strava UTC date."""
    return (
        datetime.strptime(local, "%Y-%m-%d %H:%M")
        .replace(tzinfo=local_timezone)
        .astimezone(UTC)
        .strftime(DATE_FORMAT)
    )


def import_strava(
    tmp_path: Path,
    chronicle_text: str,
    rows: list[tuple[str, str, int, float]],
    names: list[str] | None = None,
) -> Timeline:
    """Load Chronicle text and import Strava activities on top of it.

    :param rows: activities as (local start, type, moving seconds, meters)
    :param names: activity names, `Name` by default
    """
    chronicle_path: Path = tmp_path / "sport.chr"
    chronicle_path.write_text(chronicle_text, encoding="utf-8")
    timeline: Timeline = Timeline()
    load_file(timeline, chronicle_path)

    lines: list[str] = [HEADER]
    for index, (start, activity_type, moving, distance) in enumerate(rows):
        lines.append(
            f'{index},"{to_strava_date(start)}",'
            f"{names[index] if names else 'Name'},{activity_type},"
            f"{moving},{distance / 1000:.2f},{moving}.0,{moving}.0,"
            f"{distance},100.0"
        )
    csv_path: Path = tmp_path / "activities.csv"
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    StravaImporter(csv_path).import_into(timeline)

    return timeline


def test_import(tmp_path: Path) -> None:
    """Activities are imported with their type, distance, and duration."""
    timeline: Timeline = import_strava(
        tmp_path,
        "",
        [
            ("2026-11-23 16:24", "Run", 1854, 4650.8),
            ("2026-11-22 10:00", "Walk", 3600, 5000.0),
            ("2026-11-21 10:00", "Snowboard", 3600, 20000.0),
        ],
    )
    run, walk = timeline.events
    assert isinstance(run, RunEvent)
    assert isinstance(walk, WalkEvent)
    assert run.distance == 4650.8  # noqa: PLR2004
    assert run.duration is not None
    assert run.duration.delta.total_seconds() == 1854  # noqa: PLR2004
    assert run.kilocalories == 100.0  # noqa: PLR2004
    assert run.time.start is not None
    assert (run.time.start.hour, run.time.start.minute) == (16, 24)


def test_skip_empty(tmp_path: Path) -> None:
    """Activities without elapsed time and distance are skipped."""
    timeline: Timeline = import_strava(
        tmp_path, "", [("2026-11-23 16:24", "Run", 0, 0.0)]
    )
    assert not timeline.events


def test_duplicate_same_start(tmp_path: Path) -> None:
    """Run with nearly the same start time is a duplicate."""
    timeline: Timeline = import_strava(
        tmp_path,
        "2026-11-23\n\n16:20 run 3km\n",
        [("2026-11-23 16:24", "Run", 1854, 4650.8)],
    )
    assert len(timeline.events) == 1


def test_not_duplicate_different_start(tmp_path: Path) -> None:
    """Run with different start time is not a duplicate."""
    timeline: Timeline = import_strava(
        tmp_path,
        "2026-11-23\n\n10:00 run 4.65km\n",
        [("2026-11-23 16:24", "Run", 1854, 4650.8)],
    )
    assert len(timeline.events) == 2  # noqa: PLR2004


def test_not_duplicate_different_type(tmp_path: Path) -> None:
    """Walk with the same start time is not a duplicate of a run."""
    timeline: Timeline = import_strava(
        tmp_path,
        "2026-11-23\n\n16:24 walk 4.65km\n",
        [("2026-11-23 16:24", "Run", 1854, 4650.8)],
    )
    assert len(timeline.events) == 2  # noqa: PLR2004


def test_duplicate_time_zone_shift(tmp_path: Path) -> None:
    """Run shifted by whole hours with similar distance is a duplicate."""
    timeline: Timeline = import_strava(
        tmp_path,
        "2018-07-15\n\n21:27 run 17.7km\n",
        [("2018-07-15 22:28", "Run", 5626, 18363.0)],
    )
    assert len(timeline.events) == 1


def test_not_duplicate_time_zone_shift(tmp_path: Path) -> None:
    """Run shifted by whole hours with different distance is not a duplicate."""
    timeline: Timeline = import_strava(
        tmp_path,
        "2012-08-12\n\n21:18 run 1030m\n",
        [("2012-08-12 23:14", "Run", 880, 2494.7)],
    )
    assert len(timeline.events) == 2  # noqa: PLR2004


def test_duplicate_same_distance(tmp_path: Path) -> None:
    """Run without time on the same day with near distance is a duplicate."""
    timeline: Timeline = import_strava(
        tmp_path,
        "2026-11-21\n\nrun 4.03km\n",
        [("2026-11-21 16:07", "Run", 1689, 4031.7)],
    )
    assert len(timeline.events) == 1


def test_duplicate_same_duration(tmp_path: Path) -> None:
    """Run without time on the same day with the same duration is a
    duplicate.
    """
    timeline: Timeline = import_strava(
        tmp_path,
        "2026-04-16\n\nrun 3.5km 16:52\n",
        [("2026-04-16 20:48", "Run", 1012, 3055.5)],
    )
    assert len(timeline.events) == 1


def test_duplicate_near_midnight(tmp_path: Path) -> None:
    """Run after midnight may be recorded on the previous day."""
    timeline: Timeline = import_strava(
        tmp_path,
        "2026-08-24\n\nrun 2.5km\n",
        [("2026-08-25 00:58", "Run", 973, 2524.9)],
    )
    assert len(timeline.events) == 1


def test_not_duplicate_different_distance(tmp_path: Path) -> None:
    """Run without time on the same day with other distance is not a
    duplicate.
    """
    timeline: Timeline = import_strava(
        tmp_path,
        "2026-11-21\n\nrun 1km\n",
        [("2026-11-21 16:07", "Run", 1689, 4031.7)],
    )
    assert len(timeline.events) == 2  # noqa: PLR2004


def test_not_duplicate_other_day(tmp_path: Path) -> None:
    """Run without time on another day is not a duplicate."""
    timeline: Timeline = import_strava(
        tmp_path,
        "2026-11-20\n\nrun 4.03km\n",
        [("2026-11-21 16:07", "Run", 1689, 4031.7)],
    )
    assert len(timeline.events) == 2  # noqa: PLR2004


def test_longboard_by_name(tmp_path: Path) -> None:
    """Activities named `Longboarding` are longboarding of any type."""
    timeline: Timeline = import_strava(
        tmp_path,
        "",
        [
            ("2022-07-26 20:39", "Skateboard", 1728, 5020.3),
            ("2022-07-16 16:03", "Snowboard", 14173, 23470.7),
            ("2022-07-09 18:53", "Snowboard", 6508, 14890.4),
        ],
        names=["Longboarding", "Longboarding ", "140 bpm"],
    )
    assert [type(event) for event in timeline.events] == [
        LongboardEvent,
        LongboardEvent,
    ]


def test_workout(tmp_path: Path) -> None:
    """General workout is imported with duration and energy."""
    timeline: Timeline = import_strava(
        tmp_path, "", [("2020-12-06 15:54", "Workout", 975, 0.0)]
    )
    (workout,) = timeline.events
    assert isinstance(workout, WorkoutEvent)
    assert workout.duration is not None
    assert workout.duration.delta.total_seconds() == 975  # noqa: PLR2004
    assert workout.energy == 100.0  # noqa: PLR2004
