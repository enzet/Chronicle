"""Tests for fitness, cumulative, and podcast episode views."""

import math
from datetime import date

import pytest

from chronicle.timeline import CommandParser, Timeline
from chronicle.value import Language
from chronicle.view.artwork import PodcastViewer
from chronicle.view.cumulative import CumulativeViewer
from chronicle.view.fitness import (
    DEFAULT_INTENSITY,
    FITNESS_DAYS,
    FitnessViewer,
)


def parse(commands: list[str]) -> Timeline:
    """Parse commands into a timeline."""
    parser: CommandParser = CommandParser()
    parser.parse_commands(commands)
    return parser.timeline


def test_run_stress_score_uses_pace() -> None:
    """One hour at threshold pace gives a stress score of 100."""
    timeline: Timeline = parse(["2026-10-01", "run 5:11/km 1:00:00"])
    viewer: FitnessViewer = FitnessViewer(timeline)
    assert viewer.get_stress_score(timeline.events[0]) == pytest.approx(100.0)


def test_run_stress_score_from_distance() -> None:
    """Pace is computed from distance and duration if not given."""
    timeline: Timeline = parse(["2026-10-01", "run 10km 51:50"])
    viewer: FitnessViewer = FitnessViewer(timeline)
    hours: float = 3110 / 3600
    assert viewer.get_stress_score(timeline.events[0]) == pytest.approx(
        hours * 100
    )


def test_run_stress_score_without_pace() -> None:
    """Default intensity is used for runs with duration only."""
    timeline: Timeline = parse(["2026-10-01", "run 30:00"])
    viewer: FitnessViewer = FitnessViewer(timeline)
    assert viewer.get_stress_score(timeline.events[0]) == pytest.approx(
        0.5 * DEFAULT_INTENSITY**2 * 100
    )


def test_non_cardio_has_no_stress() -> None:
    """Strength exercises and events without duration have no stress."""
    timeline: Timeline = parse(["2026-10-01", "chin_ups 10,8,8", "run 5km"])
    viewer: FitnessViewer = FitnessViewer(timeline)
    assert [viewer.get_stress_score(e) for e in timeline.events] == [0, 0]


def test_fitness_follows_moving_average() -> None:
    """Fitness after one run decays exponentially, form lags one day."""
    timeline: Timeline = parse(["2026-10-01", "run 5:11/km 1:00:00"])
    loads = FitnessViewer(timeline).compute(until=date(2026, 10, 3))

    assert [x.day for x in loads] == [
        date(2026, 10, 1),
        date(2026, 10, 2),
        date(2026, 10, 3),
    ]
    first_fitness: float = 100 * (1 - math.exp(-1 / FITNESS_DAYS))
    assert loads[0].fitness == pytest.approx(first_fitness)
    assert loads[0].form == 0
    assert loads[1].fitness == pytest.approx(
        first_fitness * math.exp(-1 / FITNESS_DAYS)
    )
    assert loads[1].form == pytest.approx(loads[0].fitness - loads[0].fatigue)


def test_cumulative_hours_by_language() -> None:
    """Hours are summed per language in time order."""
    timeline: Timeline = parse(
        [
            "2026-10-01",
            "watch .fr 1:00:00",
            "listen .fr 30:00",
            "2026-10-02",
            "watch .de 2:00:00",
            "watch 1:00:00",
        ]
    )
    data = CumulativeViewer(timeline).collect(["watch", "listen"])
    assert [total for _, total in data[Language("fr")]] == [1.0, 1.5]
    assert [total for _, total in data[Language("de")]] == [2.0]
    assert len(data) == 2  # noqa: PLR2004


def test_podcast_episodes() -> None:
    """Only listening events with episode numbers are collected."""
    timeline: Timeline = parse(
        [
            'podcast @inner_french = "Inner French"',
            "2026-10-01",
            "listen @inner_french e170",
            "listen @inner_french e169",
            "listen @inner_french 10:00",
        ]
    )
    episodes = PodcastViewer(timeline).collect_episodes()
    assert [e for _, e in episodes["Inner French"]] == [169, 170]
