"""SVG sparkline and colour helpers for the dashboard."""

from dataclasses import dataclass

# Layout constants.
_COLUMNS = 8
_CARD_WIDTH = 100
_CARD_HEIGHT = 140
_GAP = 8
_PADDING = 16
_HEADER_HEIGHT = 32
_SPARKLINE_WIDTH = _CARD_WIDTH - 16
_SPARKLINE_HEIGHT = 88
_GRAPH_CARD_HEIGHT = _SPARKLINE_HEIGHT + 2

# SVG colours.
_BACKGROUND = "#F5F5F5"
_SURFACE = "#FFFFFF"
_TEXT = "#1A1A1A"
_MUTED = "#999999"
_GREEN = "#00C000"
_ORANGE = "#FF8800"
_NEUTRAL = "#AAAAAA"

GRADIENTS = [
    ((0xFF, 0x88, 0x33), (0xFF, 0x33, 0x33)),  # ("#FF8833", "#FF3333"),
    ((0xEE, 0xFF, 0x00), (0xFF, 0xCC, 0x00)),  # ("#EEFF00", "#FFCC00"),
    ((0x00, 0xDD, 0x00), (0x99, 0xDD, 0x00)),  # ("#00DD00", "#99DD00"),
]
GRADIENTS_BLACK = [
    ((0x30, 0x30, 0x30), (0x00, 0x00, 0x00)),  # ("#444444", "#000000"),
    ((0x98, 0x98, 0x98), (0x68, 0x68, 0x68)),  # ("#AAAAAA", "#666666"),
    ((0xFF, 0xFF, 0xFF), (0xD0, 0xD0, 0xD0)),  # ("#FFFFFF", "#CCCCCC"),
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


def sparkline_svg(
    values: list[float],
    today: float,
    thresholds: Thresholds,
    alpha: float,
    origin_x: int,
    origin_y: int,
    thresholds_series: list[Thresholds] | None = None,
    discrete_thresholds: DiscreteThresholds | None = None,
) -> str:
    """Return SVG elements for a sparkline card body at (origin_x, origin_y)."""
    all_values = [*values, today]
    smoothed = make_ema(all_values, alpha)

    show = 40
    visible_values = all_values[-(show + 1) :]
    visible_smoothed = smoothed[-(show + 1) :]

    positives = [v for v in visible_values if v > 0]
    if not positives:
        return ""

    max_val = max(positives) * 1.12
    if max_val == 0:
        return ""

    # When a per-day series is provided, ensure max_val is tall enough to
    # accommodate the highest threshold so reference lines stay visible.
    if thresholds_series:
        visible_thresholds = thresholds_series[-(show + 1) :]
        max_threshold = max(
            (ts.goal or ts.soft_min or 0.0) for ts in visible_thresholds
        )
        max_val = max(max_val, max_threshold * 1.12)

    if thresholds:
        max_val = max(
            max_val, (thresholds.goal or thresholds.soft_min or 0.0) * 1.12
        )

    if discrete_thresholds is not None:
        color = discrete_color(all_values, discrete_thresholds)
    else:
        color = metric_color(smoothed[-1], thresholds)
    bar_count = len(visible_values)
    wide = 6
    gap = 0.6
    # Last two bars are `wide`× wider; solve for unit bar_width so all fits.
    total_units = bar_count - 2 + 2 * wide
    bar_width = max(
        1.0, (_SPARKLINE_WIDTH - (bar_count - 1) * gap) / total_units
    )

    # Pre-compute left edge and centre x for each bar.
    _bar_left: list[float] = []
    _bar_center: list[float] = []
    _pos = float(origin_x)
    for _i in range(bar_count):
        _w = bar_width * wide if _i >= bar_count - 2 else bar_width
        _bar_left.append(_pos)
        _bar_center.append(_pos + _w / 2)
        _pos += _w + gap

    def bar_center_x(i: int) -> float:
        return _bar_center[i]

    def value_y(v: float) -> float:
        return origin_y + _SPARKLINE_HEIGHT - (v / max_val) * _SPARKLINE_HEIGHT

    parts: list[str] = []

    if discrete_thresholds is None:
        if thresholds_series:
            visible_thresholds_series: list[Thresholds] = thresholds_series[
                -(show + 1) :
            ]
            for function, width in (
                (lambda x: x.hard_min, 0.5),
                (lambda x: x.soft_min, 0.5),
                (lambda x: x.goal, 1),
                (lambda x: x.soft_max, 0.5),
                (lambda x: x.hard_max, 0.5),
            ):
                goals: list[float] = [
                    function(threshold) or 0.0
                    for threshold in visible_thresholds_series
                ]
                goals = make_ema(goals, alpha)
                goal_points: list[str] = [
                    f"{bar_center_x(i):.1f},{value_y(ts):.1f}"
                    for i, ts in enumerate(goals)
                ]
                if goal_points:
                    parts.append(
                        f'<polyline points="{" ".join(goal_points)}"'
                        f' fill="none" stroke="{_TEXT}" stroke-width="{width}"'
                        f' stroke-linejoin="round"/>'
                    )
        elif thresholds.goal is not None:
            for threshold, width in (
                (thresholds.hard_min, 0.5),
                (thresholds.soft_min, 0.5),
                (thresholds.goal, 1),
                (thresholds.soft_max, 0.5),
                (thresholds.hard_max, 0.5),
            ):
                if threshold:
                    line_y = value_y(threshold)
                    parts.append(
                        f'<line x1="{origin_x}" y1="{line_y:.1f}"'
                        f' x2="{origin_x + _SPARKLINE_WIDTH}"'
                        f' y2="{line_y:.1f}"'
                        f' stroke="{_TEXT}" stroke-width="{width}"/>'
                    )

    # Bars.
    for i, v in enumerate(visible_values):
        if not v:
            continue
        bar_x = _bar_left[i]
        bar_height = (v / max_val) * _SPARKLINE_HEIGHT
        bar_y = origin_y + _SPARKLINE_HEIGHT - bar_height
        is_highlighted = i >= bar_count - 2
        opacity = "0.55" if is_highlighted else "0.18"
        w = bar_width * wide if is_highlighted else bar_width
        parts.append(
            f'<rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{w:.1f}"'
            f' height="{bar_height:.1f}" fill="{color}" opacity="{opacity}"/>'
        )

    if discrete_thresholds is None:
        # EMA polyline.
        points = " ".join(
            f"{bar_center_x(i):.1f},{value_y(v):.1f}"
            for i, v in enumerate(visible_smoothed)
        )
        parts.append(
            f'<polyline points="{points}" fill="none" stroke="{color}"'
            f' stroke-width="1.5" stroke-linejoin="round"'
            f' stroke-linecap="round"/>'
        )

    return "\n".join(parts)


_R_COLOR_STOPS: list[tuple[int, int, int]] = [
    (255, 0, 0),
    (255, 128, 0),
    (255, 255, 0),
    (0, 0xC0, 0),
]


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
    if goal is not None and soft_max is not None and value < soft_max:
        denom = soft_max - goal
        return 2 + (soft_max - value) / denom if denom else 2
    if hard_max is not None and soft_max is not None and value < hard_max:
        denom = hard_max - soft_max
        return 1 + (hard_max - value) / denom if denom else 1
    return 3


def r_to_hex_color(r: float) -> str:
    """Convert r value to color."""
    r = max(0.0, min(3.0, r))
    low = min(2, int(r))
    fraction = r - low
    r2, g2, b2 = GRADIENTS[low][0]
    r1, g1, b1 = GRADIENTS[low][1]
    red = int(r1 + fraction * (r2 - r1))
    green = int(g1 + fraction * (g2 - g1))
    blue = int(b1 + fraction * (b2 - b1))
    return f"#{red:02x}{green:02x}{blue:02x}"


def cell_style(r: float | None) -> str:
    """Get hystogram cell color."""
    if r is None:
        return "background:#00000011"
    return f"background:{r_to_hex_color(r)}88"
