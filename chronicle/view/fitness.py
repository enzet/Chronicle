"""Training load: fitness, fatigue, and form computed from cardio events.

Every run, hike, and longboard event with known duration gets a stress score:

- run: running training stress score (rTSS), `hours * intensity² * 100`, where
  intensity is threshold pace divided by the event pace;
- hike and longboard: heart-rate training impulse (TRIMP) with an assumed
  average heart rate, because events have no heart-rate data.

Fitness and fatigue are exponentially weighted moving averages of daily stress
with 42-day and 7-day time constants.  Form is the difference between fitness
and fatigue of the previous day.

Optional `fitness` object in settings: `threshold_pace` (seconds per kilometer),
`heart_rate_rest`, `heart_rate_maximum` (beats per minute).
"""

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from chronicle.event.core import Event
from chronicle.event.sport import HikeEvent, LongboardEvent, RunEvent
from chronicle.settings import Settings
from chronicle.timeline import Timeline

FITNESS_DAYS: int = 42
"""Time constant of fitness (chronic training load) in days."""

FATIGUE_DAYS: int = 7
"""Time constant of fatigue (acute training load) in days."""

DEFAULT_THRESHOLD_PACE: float = 311.0
"""Default threshold pace in seconds per kilometer (5:11/km)."""

DEFAULT_INTENSITY: float = 290.0 / 311.0
"""Running intensity used when the pace of a run is unknown."""

DEFAULT_HEART_RATE_REST: float = 65.0
DEFAULT_HEART_RATE_MAXIMUM: float = 190.0

ASSUMED_HEART_RATE: dict[type[Event], float] = {
    HikeEvent: 120.0,
    LongboardEvent: 130.0,
}
"""Assumed average heart rate for events scored with TRIMP."""


@dataclass
class TrainingLoad:
    """Training load values for one day."""

    day: date
    stress: float
    fitness: float
    fatigue: float
    form: float


class FitnessViewer:
    """Viewer of fitness, fatigue, and form."""

    def __init__(
        self, timeline: Timeline, settings: Settings | None = None
    ) -> None:
        self.timeline: Timeline = timeline

        parameters: dict[str, Any] = (
            settings.get("fitness", {}) if settings else {}
        )
        self.threshold_pace: float = float(
            parameters.get("threshold_pace", DEFAULT_THRESHOLD_PACE)
        )
        self.heart_rate_rest: float = float(
            parameters.get("heart_rate_rest", DEFAULT_HEART_RATE_REST)
        )
        self.heart_rate_maximum: float = float(
            parameters.get("heart_rate_maximum", DEFAULT_HEART_RATE_MAXIMUM)
        )
        is_female: bool = bool(settings and settings.get("sex") == "female")
        self.trimp_factor: float = 1.67 if is_female else 1.92

    def get_run_intensity(self, event: RunEvent) -> float:
        """Get intensity of a run: threshold pace divided by run pace."""

        pace: float | None = None
        if event.pace is not None:
            pace = event.pace.total_seconds()
        elif event.duration is not None and event.distance:
            pace = event.duration.total_seconds() / (event.distance / 1000)

        if not pace:
            return DEFAULT_INTENSITY
        return self.threshold_pace / pace

    def get_stress_score(self, event: Event) -> float:
        """Get training stress score of an event, 0 for non-cardio events."""

        if not isinstance(event, RunEvent | HikeEvent | LongboardEvent):
            return 0.0

        duration: float | None = event.get_duration()
        if not duration:
            return 0.0

        if isinstance(event, RunEvent):
            intensity: float = self.get_run_intensity(event)
            return duration / 3600 * intensity**2 * 100

        heart_rate: float = ASSUMED_HEART_RATE[type(event)]
        reserve: float = (heart_rate - self.heart_rate_rest) / (
            self.heart_rate_maximum - self.heart_rate_rest
        )
        impulse: float = reserve * 0.64 * math.exp(self.trimp_factor * reserve)
        return impulse * duration / 100

    def get_daily_stress(self) -> dict[date, float]:
        """Get sum of stress scores for every day with cardio events."""

        stress: dict[date, float] = defaultdict(float)
        for event in self.timeline.events:
            score: float = self.get_stress_score(event)
            if score > 0:
                stress[event.time.get_moment().date()] += score
        return stress

    def compute(self, until: date | None = None) -> list[TrainingLoad]:
        """Compute training load for every day since the first cardio event."""

        stress: dict[date, float] = self.get_daily_stress()
        if not stress:
            return []

        fitness_rate: float = 1 - math.exp(-1 / FITNESS_DAYS)
        fatigue_rate: float = 1 - math.exp(-1 / FATIGUE_DAYS)

        result: list[TrainingLoad] = []
        fitness: float = 0.0
        fatigue: float = 0.0
        day: date = min(stress)
        last_day: date = until or max(
            *stress, datetime.now().astimezone().date()
        )

        while day <= last_day:
            score: float = stress.get(day, 0.0)
            form: float = fitness - fatigue
            fitness += (score - fitness) * fitness_rate
            fatigue += (score - fatigue) * fatigue_rate
            result.append(TrainingLoad(day, score, fitness, fatigue, form))
            day += timedelta(days=1)

        return result

    def get_status(self) -> str:
        """Get current fitness, fatigue, and form as text."""

        loads: list[TrainingLoad] = self.compute()
        if not loads:
            return "No fitness data."
        last: TrainingLoad = loads[-1]
        return (
            f"Fitness: {last.fitness:.2f}, fatigue: {last.fatigue:.2f}, "
            f"form: {last.form:.2f}."
        )

    def plot(self, path: Path | None = None, days: int = 0) -> None:
        """Plot fitness, fatigue, and form.

        :param path: file to save the plot to, show the plot if `None`
        :param days: show only the last `days` days if not zero
        """
        from matplotlib import pyplot as plt

        loads: list[TrainingLoad] = self.compute()
        if days:
            loads = loads[-days:]
        if not loads:
            return

        plt.rcParams["font.family"] = "SF Pro"
        plt.rcParams["font.size"] = 9
        for position in ("right", "top", "left", "bottom"):
            plt.rcParams[f"axes.spines.{position}"] = False
        for axis in ("x", "y"):
            plt.rcParams[f"{axis}tick.major.size"] = 0

        days_: list[date] = [x.day for x in loads]

        fig, ax = plt.subplots()
        ax.fill_between(
            days_,  # ty: ignore[invalid-argument-type]
            [x.fitness for x in loads],
            color="#FF0000",
            alpha=0.1,
        )
        ax.plot(
            days_,  # ty: ignore[invalid-argument-type]
            [x.fitness for x in loads],
            color="#FF0000",
            linewidth=1.5,
            label="fitness",
        )
        ax.plot(
            days_,  # ty: ignore[invalid-argument-type]
            [x.fatigue for x in loads],
            color="#AAAAAA",
            linewidth=0.5,
            label="fatigue",
        )
        ax.plot(
            days_,  # ty: ignore[invalid-argument-type]
            [x.form for x in loads],
            color="#000000",
            linewidth=0.5,
            label="form",
        )
        ax.axhline(0, color="#DDDDDD", linewidth=0.5, zorder=0)
        ax.grid(visible=True, which="both", axis="y", linewidth=0.2)
        ax.legend(loc="upper left")

        if path:
            fig.set_size_inches(14, 4)
            fig.savefig(path)
        else:
            plt.show()
