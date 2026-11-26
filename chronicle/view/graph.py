"""Metric scoring and colour helpers for the dashboard."""

from dataclasses import dataclass

# Colors.
_GREEN = "#00C000"
_ORANGE = "#FF8800"
_NEUTRAL = "#AAAAAA"

GRADIENTS = [
    ((0xFF, 0x88, 0x33), (0xFF, 0x33, 0x33)),  # ("#FF8833", "#FF3333"),
    ((0xEE, 0xFF, 0x00), (0xFF, 0xCC, 0x00)),  # ("#EEFF00", "#FFCC00"),
    ((0x00, 0xDD, 0x00), (0x99, 0xDD, 0x00)),  # ("#00DD00", "#99DD00"),
]
_RED = "#" + "".join(f"{x:02x}" for x in GRADIENTS[0][1])

# ANSI terminal colours.
_ANSI_GREEN = "\033[32m"
_ANSI_ORANGE = "\033[33m"
_ANSI_RED = "\033[31m"
_ANSI_NEUTRAL = "\033[37m"
_ANSI_RESET = "\033[0m"
_ANSI_BY_SVG: dict[str, str] = {
    _GREEN: _ANSI_GREEN,
    _ORANGE: _ANSI_ORANGE,
    _RED: _ANSI_RED,
    _NEUTRAL: _ANSI_NEUTRAL,
}
_CLI_COLS = 3


@dataclass
class Thresholds:
    """Five-level threshold values for a metric.

    hard_min: dangerous min (red below)
    soft_min: health min (orange below, green above)
    goal: health ideal (reference line)
    soft_max: health max (green below, orange above)
    hard_max: dangerous max (red above)

    Without `hard_min` and `soft_min`, values below the goal get the best
    score; without `soft_max` and `hard_max`, values above it do.
    """

    hard_min: float | None = None
    soft_min: float | None = None
    goal: float | None = None
    soft_max: float | None = None
    hard_max: float | None = None


@dataclass
class WindowCondition:
    """A condition satisfied when a window of days contains enough events."""

    count: int
    days: int


@dataclass
class DiscreteThresholds:
    """Window-based thresholds for discrete (count) metrics."""

    hard_min: WindowCondition | None = None
    soft_min: WindowCondition | None = None
    goal: WindowCondition | None = None


def make_ema(values: list[float], alpha: float) -> list[float]:
    """Compute exponential moving average."""
    result: list[float] = []
    current: float | None = None
    for v in values:
        sample = v if v > 0 else 0.0
        current = (
            sample
            if current is None
            else alpha * current + (1 - alpha) * sample
        )
        result.append(current if current is not None else 0.0)
    return result


def discrete_color(values: list[float], dt: DiscreteThresholds) -> str:
    """Color based on whether recent window conditions are satisfied."""

    def _met(cond: WindowCondition | None) -> bool:
        if cond is None:
            return True
        window = values[-cond.days :]
        return any(v >= cond.count for v in window)

    if not _met(dt.hard_min):
        return _RED
    if not _met(dt.soft_min) or not _met(dt.goal):
        return _ORANGE
    return _GREEN


def metric_color(last_ema: float, thresholds: Thresholds) -> str:
    """Get metric color."""
    l1, l2, l4, l5 = (
        thresholds.hard_min,
        thresholds.soft_min,
        thresholds.soft_max,
        thresholds.hard_max,
    )
    if l1 is None and l2 is None and l4 is None and l5 is None:
        return _NEUTRAL
    if (l1 is not None and last_ema < l1) or (l5 is not None and last_ema > l5):
        return _RED
    if (l2 is not None and last_ema < l2) or (l4 is not None and last_ema > l4):
        return _ORANGE
    return _GREEN


def compute_r(value: float, thresholds: Thresholds) -> float | None:
    """Compute a normalized health score from 0 to 3.

    :return: `None` when the required thresholds are absent.
    """
    hard_min = thresholds.hard_min
    soft_min = thresholds.soft_min
    goal = thresholds.goal
    soft_max = thresholds.soft_max
    hard_max = thresholds.hard_max

    if hard_min is not None and value < hard_min:
        return value / hard_min if hard_min != 0 else 0.0
    if hard_min is not None and soft_min is not None and value < soft_min:
        denom = soft_min - hard_min
        return 1 + (value - hard_min) / denom if denom else 1
    if soft_min is not None and goal is not None and value < goal:
        denom = goal - soft_min
        return 2 + (value - soft_min) / denom if denom else 2
    if goal is not None and value < goal:
        # No minimum thresholds: values below the goal are not punished.
        return 3
    if goal is not None and soft_max is not None and value < soft_max:
        denom = soft_max - goal
        return 2 + (soft_max - value) / denom if denom else 2
    if hard_max is not None and soft_max is not None and value < hard_max:
        denom = hard_max - soft_max
        return 1 + (hard_max - value) / denom if denom else 1
    return 3
