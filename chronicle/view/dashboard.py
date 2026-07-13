"""Static SVG dashboard generation."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal, cast

from chronicle.settings import Settings
from chronicle.summary.core import Summary
from chronicle.timeline import Timeline
from chronicle.value import Language
from chronicle.view.food import FoodViewer
from chronicle.view.graph import (
    _CARD_WIDTH,
    _CLI_COLS,
    _GAP,
    _GRAPH_CARD_HEIGHT,
    _GREEN,
    _NEUTRAL,
    _ORANGE,
    _RED,
    _SPARKLINE_HEIGHT,
    _SPARKLINE_WIDTH,
    DiscreteThresholds,
    Thresholds,
    WindowCondition,
    cell_style,
    compute_r,
    discrete_color,
    make_ema,
    metric_color,
    sparkline_svg,
)
from chronicle.view.sport import SportViewer

DASHBOARD_CSS_PATH: Path = Path(__file__).parent / "dashboard.css"

_RUSSIAN = Language.from_json("ru")
_ENGLISH = Language.from_json("en")
_KNOWN_LANGUAGES = {_RUSSIAN, _ENGLISH}
DAY_THRESHOLD: int = 5


local_timezone = datetime.now().astimezone().tzinfo
_TABLE_DAYS: int = int(
    (
        datetime.now(tz=local_timezone)
        - datetime(2026, 3, 12, tzinfo=local_timezone)
    ).days
)


@dataclass
class MetricData:
    """Processed time-series data for a single dashboard metric."""

    key: str
    label: str
    action: str
    unit: str
    alpha: float
    values: list[float]
    today: float
    thresholds: Thresholds
    thresholds_series: list[Thresholds] | None = None
    discrete_thresholds: DiscreteThresholds | None = None
    display_settings: dict[str, str] = field(default_factory=dict)

    def get_card(self, index: int) -> str:
        """Return an SVG element containing the sparkline graph."""
        sparkline_x = 1
        sparkline_y = 1
        clip_id = f"g{index}"
        parts: list[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg"'
            f' width="{_CARD_WIDTH}" height="{_GRAPH_CARD_HEIGHT}"'
            f' viewBox="0 0 {_CARD_WIDTH} {_GRAPH_CARD_HEIGHT}">',
            f'<clipPath id="{clip_id}">'
            f'<rect x="{sparkline_x}" y="{sparkline_y}"'
            f' width="{_SPARKLINE_WIDTH}" height="{_SPARKLINE_HEIGHT}"/>'
            f"</clipPath>",
            f'<g clip-path="url(#{clip_id})">',
            sparkline_svg(
                self.values,
                self.today,
                self.thresholds,
                self.alpha,
                sparkline_x,
                sparkline_y,
                self.thresholds_series,
                self.discrete_thresholds,
            ),
            "</g>",
            "</svg>",
        ]
        return "\n".join(parts)

    def get_r(self) -> float | None:
        all_values = [*self.values, self.today]
        smoothed = make_ema(all_values, self.alpha)
        return compute_r(smoothed[-1], self.thresholds)


@dataclass
class MetricsSection:
    """Dashboard section with metrics."""

    label: str
    display_settings: dict[str, str]
    metrics: list[MetricData] = field(default_factory=list)

    def add(self, data: MetricData) -> None:
        self.metrics.append(data)

    def get_min_r(self) -> float:
        return min(
            metric.get_r()
            for metric in self.metrics
            if metric.get_r() is not None
        )


@dataclass
class DashboardData:
    """Aggregated data returned by get_dashboard_data."""

    timestamp: str
    metrics: dict[str, MetricsSection]

    def __init__(self, timeline: Timeline, settings: Settings) -> None:
        """Extract dashboard data from the timeline."""

        now: datetime = datetime.now().astimezone()
        today_start: datetime = datetime(
            now.year, now.month, now.day, tzinfo=local_timezone
        )
        if now.hour < DAY_THRESHOLD:
            today_start += timedelta(days=-1)

        history_start: datetime = now - timedelta(days=700)
        history_filter = Timeline.get_filter(history_start, None)
        days = list(timeline.get_events_by_day(history_filter))

        sections_config: list[dict] = settings.get("dashboard", {}).get(
            "sections", []
        )
        all_metric_ids: set[str] = {
            m["id"] for sec in sections_config for m in sec.get("metrics", [])
        }
        # Always extract these to support dynamic energy thresholds.
        ids_to_extract: set[str] = all_metric_ids | {
            "energy_expenditure",
            "move_energy",
            "body_weight_kg",
        }

        raw_values: dict[str, list[float]] = {
            metric_id: [] for metric_id in ids_to_extract
        }
        today_index: int | None = None

        def _get_extractor(metric_id: str) -> Callable[[Summary], float] | None:
            if metric_id in _EXTRACTORS:
                return _EXTRACTORS[metric_id]
            if metric_id.startswith("post_count_"):
                return _post_extractor(metric_id[len("post_count_") :])
            if metric_id.startswith("reply_count_"):
                return _reply_extractor(metric_id[len("reply_count_") :])
            if metric_id.startswith("post_day_"):
                return _post_day_extractor(metric_id[len("post_day_") :])
            if metric_id.startswith("reply_day_"):
                return _reply_day_extractor(metric_id[len("reply_count_") :])
            if metric_id.startswith("clean_") and metric_id.endswith("_day"):
                return _clean_day_extractor(
                    metric_id[len("clean_") : -len("_day")]
                )
            if metric_id.startswith("cut_") and metric_id.endswith("_day"):
                return _cut_day_extractor(metric_id[len("cut_") : -len("_day")])
            if metric_id.startswith("shave_") and metric_id.endswith("_day"):
                return _shave_day_extractor(
                    metric_id[len("shave_") : -len("_day")]
                )
            if metric_id.startswith("muscle_") and metric_id.endswith("_day"):
                return _muscle_extractor(
                    metric_id[len("muscle_") : -len("_day")]
                )
            return None

        for i, (day, _, summary) in enumerate(days):
            for metric_id in ids_to_extract:
                extractor = _get_extractor(metric_id)
                raw_values[metric_id].append(
                    extractor(summary) if extractor else 0.0
                )
            if day >= today_start:
                today_index = i
                break

        self.metrics = {}

        for section_config in sections_config:
            section_label: str = section_config["label"]
            section: MetricsSection = MetricsSection(
                section_label, section_config.get("display", {})
            )
            for metric_config in section_config.get("metrics", []):
                metric_id = metric_config["id"]
                all_vals = raw_values.get(metric_id, [])
                if today_index is not None:
                    values = all_vals[:today_index]
                    today_value = (
                        all_vals[today_index]
                        if today_index < len(all_vals)
                        else 0.0
                    )
                else:
                    values = all_vals
                    today_value = 0.0

                def _lv(cfg: dict, key: str) -> float | None:
                    v = cfg.get(key)
                    if v is None or isinstance(v, dict):
                        return None
                    return float(v)

                def _wc(cfg: dict, key: str) -> WindowCondition | None:
                    v = cfg.get(key)
                    if isinstance(v, dict):
                        return WindowCondition(
                            count=int(v["count"]), days=int(v["days"])
                        )
                    return None

                is_discrete = metric_config.get("type") == "discrete"
                discrete_thresholds: DiscreteThresholds | None = None
                if is_discrete:
                    discrete_thresholds = DiscreteThresholds(
                        hard_min=_wc(metric_config, "hard_min"),
                        soft_min=_wc(metric_config, "soft_min"),
                        goal=_wc(metric_config, "goal"),
                    )

                thresholds = Thresholds(
                    hard_min=_lv(metric_config, "hard_min"),
                    soft_min=_lv(metric_config, "soft_min"),
                    goal=_lv(metric_config, "goal"),
                    soft_max=_lv(metric_config, "soft_max"),
                    hard_max=_lv(metric_config, "hard_max"),
                )
                # For the energy metric, build per-day thresholds using the
                # Mifflin-St Jeor BMR adjusted by daily energy expenditure.
                series: list[Thresholds] | None = None
                if metric_id == "energy" and today_index is not None:
                    height_cm = float(settings.get("height", 170))
                    age = int(settings.get("age", 30))
                    sex_raw = str(settings.get("sex", "male"))
                    if sex_raw not in ("male", "female"):
                        raise ValueError
                    sex: Literal["male", "female"] = cast(
                        "Literal['male', 'female']", sex_raw
                    )
                    weights = raw_values.get("body_weight_kg", [])
                    expenditures = [
                        e + m
                        for e, m in zip(
                            raw_values["energy_expenditure"],
                            raw_values["move_energy"],
                            strict=False,
                        )
                    ]
                    fallback_l2 = float(metric_config.get("soft_min", 0.0))
                    series = []
                    for j, expenditure in enumerate(expenditures):
                        w = weights[j] if j < len(weights) else 0.0
                        bmr = (
                            _mifflin_bmr(w, height_cm, age, sex)
                            if w > 0
                            else fallback_l2
                        )
                        series.append(
                            Thresholds(
                                hard_min=bmr + expenditure,
                                soft_min=bmr + expenditure + 200.0,
                                goal=bmr + expenditure + 500.0,
                            )
                        )
                    today_weight = (
                        weights[today_index]
                        if today_index < len(weights)
                        else 0.0
                    )
                    today_bmr = (
                        _mifflin_bmr(today_weight, height_cm, age, sex)
                        if today_weight > 0
                        else fallback_l2
                    )
                    today_expenditure = (
                        expenditures[today_index]
                        if today_index < len(expenditures)
                        else 0.0
                    )
                    thresholds.soft_min = today_bmr + today_expenditure
                    if thresholds.goal is not None:
                        thresholds.goal = thresholds.soft_min + 200.0
                section.add(
                    MetricData(
                        key=metric_id,
                        label=metric_config.get("label", metric_id),
                        action=metric_config.get("action"),
                        unit=metric_config.get("unit", ""),
                        alpha=float(metric_config.get("alpha", 0.9)),
                        values=values,
                        today=round(today_value, 2),
                        thresholds=thresholds,
                        thresholds_series=series,
                        discrete_thresholds=discrete_thresholds,
                        display_settings=metric_config.get("display", {}),
                    )
                )
            self.metrics[section_label] = section

        self.timestamp = now.isoformat()

    def get_metrics(self) -> list[MetricData]:
        x = []
        for section in self.metrics.values():
            x += section.metrics
        return x


def _post_extractor(service_id: str) -> Callable[[Summary], float]:
    return lambda s: float(s.posts.get(service_id, 0))


def _reply_extractor(service_id: str) -> Callable[[Summary], float]:
    return lambda s: float(s.replies.get(service_id, 0))


def _post_day_extractor(service_id: str) -> Callable[[Summary], float]:
    return lambda s: 1.0 if s.posts.get(service_id, 0) >= 1 else 0.0


def _reply_day_extractor(service_id: str) -> Callable[[Summary], float]:
    return lambda s: 1.0 if s.replies.get(service_id, 0) >= 1 else 0.0


def _clean_day_extractor(object_id: str) -> Callable[[Summary], float]:
    return lambda s: 1.0 if object_id in s.cleaned else 0.0


def _cut_day_extractor(object_id: str) -> Callable[[Summary], float]:
    return lambda s: 1.0 if object_id in s.cut else 0.0


def _shave_day_extractor(object_id: str) -> Callable[[Summary], float]:
    return lambda s: 1.0 if object_id in s.shaved else 0.0


def _muscle_extractor(group: str) -> Callable[[Summary], float]:
    return lambda s: s.muscle_groups.get(group, 0) * 2


_EXTRACTORS: dict[str, Callable[[Summary], float]] = {
    "sport_sessions": lambda s: float(s.sport_sessions),
    "body_weight_kg": lambda s: s.body_weight_kg or 0.0,
    "energy_expenditure": lambda s: s.energy_expenditure,
    "move_energy": lambda s: s.move_energy,
    "cardio_distance_km": lambda s: s.cardio_distance / 1000.0,
    "move_distance_km": lambda s: s.move_distance / 1000.0,
    "strength_tonnage": lambda s: s.strength_tonnage,
    "read_pages_total": lambda s: sum(s.read_pages.values()),
    "learning_languages": lambda s: (
        (
            sum(sum(v.values()) for v in s.learn_language.values())
            + sum(v for k, v in s.read.items() if k not in _KNOWN_LANGUAGES)
            + sum(v for k, v in s.speak.items() if k not in _KNOWN_LANGUAGES)
            + sum(
                sum(value.values())
                for language, value in s.watch.items()
                if language not in _KNOWN_LANGUAGES
            )
            + sum(
                sum(value.values())
                for language, value in s.listen.items()
                if language not in _KNOWN_LANGUAGES
            )
            + sum(
                sum(value.values())
                for language, value in s.write.items()
                if language not in _KNOWN_LANGUAGES
            )
        )
        / 60.0
    ),
    "energy": lambda s: s.energy,
    "carbohydrates": lambda s: s.carbohydrates,
    "protein": lambda s: s.protein,
    "fat": lambda s: s.fat,
    "saturated_fat": lambda s: s.saturated_fat,
    "dairy_saturated_fat": lambda s: s.dairy_saturated_fat,
    "fiber": lambda s: s.fiber,
    "added_sugar": lambda s: s.added_sugar,
    "omega3": lambda s: s.omega3,
    "calcium": lambda s: s.calcium,
    "iron": lambda s: s.iron,
    "magnesium": lambda s: s.magnesium,
    "zinc": lambda s: s.zinc,
    "potassium": lambda s: s.potassium,
    "sodium": lambda s: s.sodium,
    "vitamin_c": lambda s: s.vitamin_c,
    "vitamin_d": lambda s: s.vitamin_d,
    "vitamin_b12": lambda s: s.vitamin_b12,
    "liquid": lambda s: s.liquid,
    "muscle_chest/upper": lambda s: float(
        s.muscle_groups.get("chest/upper", 0)
    ),
    "muscle_chest/mid": lambda s: float(s.muscle_groups.get("chest/mid", 0)),
    "muscle_back/vertical": lambda s: float(
        s.muscle_groups.get("back/vertical", 0)
    ),
    "muscle_back/horizontal": lambda s: float(
        s.muscle_groups.get("back/horizontal", 0)
    ),
    "muscle_shoulders/side": lambda s: float(
        s.muscle_groups.get("shoulders/side", 0)
    ),
    "muscle_shoulders/rear": lambda s: float(
        s.muscle_groups.get("shoulders/rear", 0)
    ),
    "muscle_arms/biceps": lambda s: float(
        s.muscle_groups.get("arms/biceps", 0)
    ),
    "muscle_arms/triceps": lambda s: float(
        s.muscle_groups.get("arms/triceps", 0)
    ),
    "muscle_core/abs": lambda s: float(s.muscle_groups.get("core/abs", 0)),
    "muscle_core/extension": lambda s: float(
        s.muscle_groups.get("core/extension", 0)
    ),
    "muscle_core/obliques": lambda s: float(
        s.muscle_groups.get("core/obliques", 0)
    ),
    "muscle_core/stabilizers": lambda s: float(
        s.muscle_groups.get("core/stabilizers", 0)
    ),
    "muscle_legs/quads": lambda s: float(s.muscle_groups.get("legs/quads", 0)),
    "muscle_legs/glutes": lambda s: float(
        s.muscle_groups.get("legs/glutes", 0)
    ),
    "muscle_legs/hamstrings": lambda s: float(
        s.muscle_groups.get("legs/hamstrings", 0)
    ),
    "muscle_calves": lambda s: float(s.muscle_groups.get("calves", 0)),
    "commits": lambda s: float(sum(s.commits.values())),
}


def _mifflin_bmr(
    weight_kg: float, height_cm: float, age: int, sex: Literal["male", "female"]
) -> float:
    """Mifflin-St Jeor basal metabolic rate in kcal/day."""
    base = 10.0 * weight_kg + 6.25 * height_cm - 5.0 * age
    return base + 5.0 if sex == "male" else base - 161.0


_SECTION_COLORS: dict[str, str] = {
    "Nutrition": "#FF8800",
    "Fitness": "#00C000",
    "Education": "#3366FF",
    "Main": "#AA44AA",
    "Development": "#009999",
    "Social": "#FF4488",
}


def _section_trends_svg(data: DashboardData, days: int = 60) -> str:
    """Return inline SVG of per-section average-r trend over the last days."""
    import io

    import matplotlib as mpl

    mpl.use("svg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(10, 3))
    x_range = list(range(-days, 1))

    for section in data.metrics.values():
        y: list[float] = []
        for day_offset in x_range:
            rs: list[float] = []
            for metric in section.metrics:
                all_vals = [*metric.values, metric.today]
                smoothed = make_ema(all_vals, metric.alpha)
                idx = len(smoothed) - 1 + day_offset
                if idx < 0:
                    continue
                ts_series = metric.thresholds_series
                if ts_series and idx < len(ts_series):
                    ts = ts_series[idx]
                else:
                    ts = metric.thresholds
                r = compute_r(smoothed[idx], ts)
                if r is not None:
                    rs.append(r)
            y.append(sum(rs) / len(rs) if rs else float("nan"))
        color = _SECTION_COLORS.get(section.label, "#888888")
        ax.plot(x_range, y, label=section.label, color=color, linewidth=1.5)

    ax.set_ylim(0, 3)
    ax.set_yticks([0, 1, 2, 3])
    ax.axhline(y=1, color=_RED, linewidth=0.5, linestyle="--", alpha=0.5)
    ax.axhline(y=2, color=_ORANGE, linewidth=0.5, linestyle="--", alpha=0.5)
    ax.legend(loc="lower left", fontsize=8, ncol=3)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()

    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()


def _table_row(
    metric: MetricData, sport_viewer: SportViewer
) -> tuple[str, float | None]:
    last_r: float | None = None

    all_vals = [*metric.values, metric.today]

    cells: list[str] = []
    if metric.discrete_thresholds is not None:
        dt = metric.discrete_thresholds
        n = len(all_vals)
        for i in range(_TABLE_DAYS):
            idx = n - _TABLE_DAYS + i
            if idx < 0:
                cells.append(
                    f'<td class="cell" style="background:{_RED}88"></td>'
                )
                continue
            v = all_vals[idx]
            if v > 0:
                cells.append(
                    f'<td style="background:{_GREEN}88" class="cell"></td>'
                )
                last_r = 3
            else:
                day_color = discrete_color(all_vals[: idx + 1], dt)
                cells.append(
                    f'<td style="background:{day_color}88" class="cell"></td>'
                )
                if day_color == _GREEN:
                    last_r = 3
                if day_color == _ORANGE:
                    last_r = 1.5
                if day_color == _RED:
                    last_r = 0
    else:
        smoothed = make_ema(all_vals, metric.alpha)
        last_14 = smoothed[-_TABLE_DAYS:]
        last_14 = [0.0] * (_TABLE_DAYS - len(last_14)) + last_14

        if metric.thresholds_series:
            ts_list = metric.thresholds_series[-_TABLE_DAYS:]
            ts_list = [Thresholds()] * (_TABLE_DAYS - len(ts_list)) + ts_list
        else:
            ts_list = [metric.thresholds] * _TABLE_DAYS

        for index, (value, ts) in enumerate(zip(last_14, ts_list, strict=True)):
            if value == 0.0:
                cells.append(
                    f'<td class="cell" style="background:{_RED}88"></td>'
                )
            else:
                r: float | None = compute_r(value, ts)
                last_r = r
                style = cell_style(r)
                attr = f' style="{style}"' if style else ""
                if index >= len(ts_list) - 1 and r:
                    cells.append(
                        '<td class="cell"></td>'
                        f'<td{attr} class="cell">{float(r):.2f}</td>'
                    )
                else:
                    cells.append(f'<td{attr} class="cell"></td>')

    row = f'<tr><td class="label">{metric.label}</td>' + "".join(cells)
    if metric.key.startswith("muscle_") and metric.key.endswith("_day"):
        muscle_group = metric.key.removeprefix("muscle_").removesuffix("_day")
        row += sport_viewer.get_subgroup_row(muscle_group)
    row += "</tr>"

    return row, last_r


HOUR_TO_CALORIES = [
    (12, 1000),
    (18, 2000),
    (23, 2600),
]
METRIC_GOAL_THRESHOLD = 3
METRIC_SOFT_MIN_THRESHOLD = 2
METRIC_HARD_MIN_THRESHOLD = 1


def print_dashboard_cli(timeline: Timeline, settings: Settings) -> None:
    """Print dashboard."""
    data: DashboardData = DashboardData(timeline, settings)
    column_width = 24
    content_w = column_width - 3

    def r_to_text(r: int) -> str:
        if r > METRIC_GOAL_THRESHOLD:
            return ""
        if r > METRIC_SOFT_MIN_THRESHOLD:
            return "!"
        if r > METRIC_HARD_MIN_THRESHOLD:
            return "!!"
        return "!!!"

    nutrition_metrics = data.metrics["Nutrition"]
    current_energy = 0
    for metric in sorted(nutrition_metrics.metrics, key=lambda x: x.get_r()):
        if metric.label == "+E":
            current_energy = metric.today

    current_hour = datetime.now().astimezone().hour
    for hour, energy in HOUR_TO_CALORIES:
        if current_hour < hour and current_energy < energy:
            print(f"Eat {energy - current_energy:.0f} kcal more.")
            break

    main_metrics = data.metrics["Main"]
    main_min_r: float = main_metrics.get_min_r()
    if main_min_r < METRIC_SOFT_MIN_THRESHOLD:
        print("Do main everyday tasks:")
        for metric in sorted(main_metrics.metrics, key=lambda x: x.get_r()):
            if metric.label in ("Teech", "Hair"):
                continue
            r = metric.get_r()
            if r and r < METRIC_SOFT_MIN_THRESHOLD:
                print(f"  - {metric.action} {r_to_text(r)}")
        print()

    sport_viewer: SportViewer = SportViewer(timeline)
    sport_metrics = data.metrics["Fitness"]
    home = []
    gym = []
    go_to_gym: bool = False
    sorted_metrics = sorted(sport_metrics.metrics, key=lambda x: x.get_r())
    for metric in sorted_metrics:
        r = metric.get_r()
        if metric.key.startswith("muscle_") and metric.key.endswith("_day"):
            group = metric.key.removeprefix("muscle_").removesuffix("_day")
            if sport_viewer.by_group[group]["home"]:
                home.append((group, r))
            if sport_viewer.by_group[group]["gym"]:
                if r and r < METRIC_HARD_MIN_THRESHOLD:
                    go_to_gym = True
                gym.append((group, r))
    main_exercises = set()

    def print_group(group: str, place: str) -> None:
        by_group = sport_viewer.by_group[group][place]
        exercises = sorted(by_group.keys(), key=lambda x: -by_group[x])
        if exercises[0] in main_exercises:
            text_exercises = exercises[0]
        else:
            text_exercises = f"\033[1m{exercises[0]}\033[0m"
        main_exercises.add(exercises[0])
        if len(exercises) > 1:
            text_exercises += ", " + ", ".join(exercises[1:])
        body_part, subtype = group.split("/")
        print(f"  {r:.2f} {body_part:9s} {subtype:10s} {text_exercises}")

    if go_to_gym:
        print("Go to gym:")
        for group, r in gym:
            if r and r < METRIC_SOFT_MIN_THRESHOLD:
                print_group(group, "gym")
        print()
    elif home:
        print("Do at home:")
        for group, r in home:
            if r and r < METRIC_SOFT_MIN_THRESHOLD:
                print_group(group, "home")
        print()

    def _fmt_value(metric: MetricData, smoothed_last: float) -> str:
        if metric.discrete_thresholds is not None:
            v = metric.today
            return f"{int(v)} {metric.unit}".strip() if v else ""
        if smoothed_last <= 0:
            return ""
        v = smoothed_last
        num = str(int(v)) if v % 1 == 0 else f"{v:.1f}"
        return f"{num} {metric.unit}".strip()

    def _cell(metric: MetricData, yc: str, tc: str, val: str) -> str:
        def get_marker(color: str) -> str:
            if color == _RED:
                return "█"
            if color == _ORANGE:
                return "▒"
            return " "

        blocks = get_marker(yc) + get_marker(tc)
        label = metric.label
        if val:
            spare = content_w - len(val) - 1
            if len(label) > spare:
                label = label[:spare]
            content = (
                label
                + " "
                + "." * (content_w - len(label) - len(val) - 2)
                + " "
                + val
            )
        else:
            content = label[:content_w].ljust(content_w)
        return f"{blocks} {content}"

    cells: list[str] = []
    for metric in data.get_metrics():
        all_values = [*metric.values, metric.today]

        if metric.discrete_thresholds is not None:
            dt = metric.discrete_thresholds
            has_history = bool(metric.values)
            yc = discrete_color(metric.values, dt) if has_history else _NEUTRAL
            tc = discrete_color(all_values, dt)
            smoothed_last = 0.0
        else:
            smoothed = make_ema(all_values, metric.alpha)
            ts = metric.thresholds_series
            if ts:
                today_idx = len(metric.values)
                yt = ts[today_idx - 1] if today_idx > 0 else metric.thresholds
                tt = ts[today_idx] if today_idx < len(ts) else metric.thresholds
            else:
                yt = tt = metric.thresholds
            prev = smoothed[-2] if len(smoothed) > 1 else 0.0
            yc = metric_color(prev, yt)
            tc = metric_color(smoothed[-1], tt)
            smoothed_last = smoothed[-1]

        val = _fmt_value(metric, smoothed_last)
        cells.append(_cell(metric, yc, tc, val))

    pad = " " * column_width
    for i in range(0, len(cells), _CLI_COLS):
        row = cells[i : i + _CLI_COLS]
        row += [pad] * (_CLI_COLS - len(row))


def generate_section_html(
    section: MetricsSection, i: int, sport_viewer: SportViewer
) -> str:
    """Generate HTML code of the section."""
    card_parts: list[str] = []
    card_parts.append('<div class="section">')
    if section.display_settings.get("show_graphs", True):
        card_parts.append(
            f'<div style="display:flex;flex-wrap:wrap;gap:{_GAP}px;">'
        )
        card_parts += [
            f"<div>"
            f'<div class="card-label">{metric.label}</div>'
            f'<div class="card-label">{metric.get_r():.2f}'
            + (
                f", {metric.today:.2f}"
                if metric.display_settings.get("show_last_value", True)
                else ""
            )
            + "</div>"
            f"{metric.get_card(i)}</div>"
            for metric in section.metrics
        ]
        card_parts.append("</div>")

    if section.display_settings.get("show_hystogram", True):
        rows: list[tuple[str, float | None]] = [
            _table_row(m, sport_viewer) for m in section.metrics
        ]
        table_body = "".join(
            x for x, _ in sorted(rows, key=lambda z: z[1] or 0.0)
        )
        card_parts.append(
            f'<table class="hystogram">\n'
            f"<tbody>{table_body}</tbody>\n"
            "</table>\n"
        )
    card_parts.append("</div>")
    return "".join(card_parts)


def generate_dashboard_html(timeline: Timeline, settings: Settings) -> str:
    """Generate a static HTML page with inline SVG and 14-day metrics table."""

    data: DashboardData = DashboardData(timeline, settings)
    sport_viewer: SportViewer = SportViewer(timeline)
    food_viewer: FoodViewer = FoodViewer(timeline)

    sections: dict[str, str] = {}
    for i, section in enumerate(data.metrics.values()):
        sections[section.label] = generate_section_html(
            section, i, sport_viewer
        )

    svg_cards = f"""
    <table>
        <tr>
            <td>{sections["Nutrition"]}</td>
            <td>
                {sections["Education"]}
                {sections["Main"]}
            </td>
        </tr>
        <tr>
            <td>{sections["Fitness"]}</td>
            <td>
                {sections["Development"]}
                {sections["Social"]}
            </td>
        </tr>
    </table>
    """

    try:
        trends_html = (
            '<div style="margin:16px 0;">'
            + _section_trends_svg(data)
            + "</div>"
        )
    except ImportError:
        trends_html = ""

    return (
        (
            "<!DOCTYPE html>\n<html>\n<head>\n"
            '<meta charset="utf-8">\n<title>Dashboard</title>\n'
            '<link rel="stylesheet" href="dashboard.css">\n</head>\n'
            "<body>\n"
            f"{trends_html}\n"
            f"{svg_cards}\n"
        )
        + sport_viewer.get_html_exercises()
        + sport_viewer.get_html_exercises_by_subgroup()
        + food_viewer.get_html_food()
        + "</body>\n</html>"
    )
