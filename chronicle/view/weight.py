"""Weight history viewer using matplotlib."""

from datetime import datetime, timedelta
from pathlib import Path

from matplotlib import pyplot as plt

from chronicle.event.common import WeightEvent
from chronicle.timeline import Timeline


class WeightViewer:
    """Viewer for body weight history."""

    def __init__(self, timeline: Timeline) -> None:
        self.timeline = timeline

    def _collect(self) -> list[tuple[datetime, float]]:
        return sorted(
            (e.time.get_moment(), e.mass.value)
            for e in self.timeline.events
            if isinstance(e, WeightEvent) and e.mass is not None
        )

    @staticmethod
    def _moving_average(
        points: list[tuple[datetime, float]], window_days: int
    ) -> list[tuple[datetime, float]]:
        result: list[tuple[datetime, float]] = []
        half = timedelta(days=window_days / 2)
        for moment, _ in points:
            nearby = [v for t, v in points if abs(t - moment) <= half]
            result.append((moment, sum(nearby) / len(nearby)))
        return result

    def plot(self, path: Path | None = None, window_days: int = 30) -> None:
        """Plot weight dots and moving-average line."""
        points = self._collect()
        if not points:
            return

        times = [t for t, _ in points]
        values = [v for _, v in points]

        avg = self._moving_average(points, window_days)
        avg_times = [t for t, _ in avg]
        avg_values = [v for _, v in avg]

        plt.rcParams["font.family"] = "SF Pro"
        plt.rcParams["font.size"] = 9
        for position in ("right", "top", "left", "bottom"):
            plt.rcParams[f"axes.spines.{position}"] = False
        for axis in ("x", "y"):
            plt.rcParams[f"{axis}tick.major.size"] = 0

        fig, ax = plt.subplots()
        ax.scatter(
            times, values, s=10, color="#AAAAAA", zorder=2, label="measurement"
        )
        ax.plot(
            avg_times,
            avg_values,
            color="#0080FF",
            linewidth=1.5,
            zorder=3,
            label=f"{window_days}-day avg",
        )
        ax.set_ylabel("kg")
        ax.legend(loc="upper left")

        if path:
            fig.set_size_inches(14, 4)
            fig.savefig(path)
        else:
            plt.show()
