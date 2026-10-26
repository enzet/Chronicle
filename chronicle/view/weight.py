"""Weight history viewer using matplotlib."""

from datetime import datetime, timedelta
from pathlib import Path

from chronicle.event.common import WeightEvent
from chronicle.settings import Settings
from chronicle.timeline import Timeline

UNDERWEIGHT_BMI: float = 18.5


class WeightViewer:
    """Viewer for body weight history."""

    def __init__(
        self, timeline: Timeline, settings: Settings | None = None
    ) -> None:
        self.timeline = timeline
        self.settings = settings

    def collect(self) -> list[tuple[datetime, float]]:
        """Return all weight measurements in kilograms, sorted by time."""
        return sorted(
            (e.time.get_moment(), e.mass.value)
            for e in self.timeline.events
            if isinstance(e, WeightEvent) and e.mass is not None
        )

    @staticmethod
    def moving_average(
        points: list[tuple[datetime, float]], window_days: int
    ) -> list[tuple[datetime, float]]:
        """Return centered moving average for every measurement."""
        result: list[tuple[datetime, float]] = []
        half = timedelta(days=window_days / 2)
        for moment, _ in points:
            nearby = [v for t, v in points if abs(t - moment) <= half]
            result.append((moment, sum(nearby) / len(nearby)))
        return result

    def plot(self, path: Path | None = None, window_days: int = 30) -> None:
        """Plot weight dots and moving-average line."""
        from matplotlib import pyplot as plt

        points = self.collect()
        if not points:
            return

        times = [t for t, _ in points]
        values = [v for _, v in points]

        plt.rcParams["font.family"] = "SF Pro"
        plt.rcParams["font.size"] = 9
        for position in ("right", "top", "left", "bottom"):
            plt.rcParams[f"axes.spines.{position}"] = False
        for axis in ("x", "y"):
            plt.rcParams[f"{axis}tick.major.size"] = 0

        fig, ax = plt.subplots()
        ax.scatter(
            times,  # ty: ignore[invalid-argument-type]
            values,
            s=10,
            color="#AAAAAA",
            zorder=2,
            label="measurement",
        )
        averages = {
            14: ("#66AAFF", 1.2),
            window_days: ("#0080FF", 1.5),
        }
        for i, (window, (color, linewidth)) in enumerate(
            sorted(averages.items())
        ):
            avg = self.moving_average(points, window)
            ax.plot(
                [t for t, _ in avg],
                [v for _, v in avg],
                color=color,
                linewidth=linewidth,
                zorder=3 + i,
                label=f"{window}-day average",
            )
        if self.settings is not None:
            height_m = float(self.settings.get("height", 170)) / 100
            underweight_mass = UNDERWEIGHT_BMI * height_m**2
            ax.axhline(
                underweight_mass,
                color="#FF0000",
                linewidth=1,
                linestyle="--",
                zorder=1,
                label="BMI 18.5",
            )
        ax.set_ylabel("kg")
        ax.legend(loc="lower right")

        if path:
            fig.set_size_inches(14, 4)
            fig.savefig(path)
        else:
            plt.show()
