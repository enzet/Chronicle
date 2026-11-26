"""HTML dashboard generation.

Renders a self-contained page: an overview of section scores with 30-day
trends, a list of the most urgent actions, and one card per section, where
every metric occupies a single compact row with a status dot, an optional
sparkline, a daily heatmap strip ending with the current score, and today's
value.
"""

import functools
import hashlib
import itertools
import math
import random
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import Enum
from html import escape, unescape
from pathlib import Path
from typing import Literal

from colour import Color

from chronicle.objects.core import Medication, Service, Text
from chronicle.settings import Settings
from chronicle.summary.core import Summary
from chronicle.timeline import Timeline
from chronicle.value import Language
from chronicle.view.food import FoodViewer
from chronicle.view.graph import (
    _CLI_COLS,
    _GREEN,
    _NEUTRAL,
    _ORANGE,
    _RED,
    DiscreteThresholds,
    Thresholds,
    WindowCondition,
    compute_r,
    discrete_color,
    make_ema,
    metric_color,
)
from chronicle.view.language import (
    SECONDS_IN_HOUR,
    LanguageLearningViewer,
    LanguageMethodServiceData,
    methods,
)
from chronicle.view.sport import SportViewer
from chronicle.view.travel import CountryDays, count_days_by_place
from chronicle.view.weight import UNDERWEIGHT_BMI, WeightViewer

_RUSSIAN = Language.from_json("ru")
_ENGLISH = Language.from_json("en")
_KNOWN_LANGUAGES = {_RUSSIAN, _ENGLISH}
DAY_THRESHOLD: int = 5
_BOOKSHELF_DAYS: int = 365
"""Books finished within this number of days are put on the bookshelf."""


local_timezone = datetime.now().astimezone().tzinfo


def _get_alpha(metric_config: dict) -> float:
    """Get EMA smoothing factor for a metric.

    If `alpha` is not set but `goal_days` is, the EMA window, 1 / (1 - alpha),
    is set to `goal_days`.
    """
    if (alpha := metric_config.get("alpha")) is not None:
        return float(alpha)
    if (goal_days := metric_config.get("goal_days")) is not None:
        return 1.0 - 1.0 / float(goal_days)
    return 0.9


Period = tuple[date | None, date | None]
"""Days from start to end inclusive, `None` for an open side."""


def parse_periods(text: str) -> list[Period]:
    """Parse periods like `2026-01-01/2026-02-01;2026-03-12/`.

    Periods are separated by `;`, an empty start or end means that the period
    is open on that side.
    """
    periods: list[Period] = []
    for part in text.split(";"):
        if not (part := part.strip()):
            continue
        start, separator, end = part.partition("/")
        if not separator:
            message: str = f"Period `{part}` should be `start/end`."
            raise ValueError(message)
        periods.append(
            (
                date.fromisoformat(start) if start else None,
                date.fromisoformat(end) if end else None,
            )
        )
    return periods


def get_active_days(
    periods: list[Period], first_day: date, count: int, alpha: float
) -> list[bool]:
    """Return for `count` days since `first_day` whether scores make sense.

    The score is an average, so it makes sense only one averaging window,
    `1 / (1 - alpha)` days, after the start of a period.
    """
    warm_up: timedelta = timedelta(days=round(1.0 / (1.0 - alpha)))
    result: list[bool] = []
    for i in range(count):
        day: date = first_day + timedelta(days=i)
        result.append(
            any(
                (start is None or start + warm_up <= day)
                and (end is None or day <= end)
                for start, end in periods
            )
        )
    return result


def _days_threshold(key: str, days: float, alpha: float) -> float:
    """Convert threshold given in days into EMA value.

    For minimum thresholds and goal: the EMA value `days` days after a single
    event, `(1 - alpha) * alpha ** days`.  So after one event the score stays
    at 3 for `goal_days`, above 2 for `soft_min_days`, above 1 for
    `hard_min_days`, and then drops below 1.

    For maximum thresholds: the EMA value right after an event when events
    happen every `days` days, `(1 - alpha) / (1 - alpha ** days)`.  So the
    limit is crossed when events happen more often than every `days` days.
    """
    if key.endswith("_max"):
        return (1.0 - alpha) / (1.0 - math.pow(alpha, days))
    return (1.0 - alpha) * math.pow(alpha, days)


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
    planned_today: float | None = None
    """Today's value if all planned events were done, if it differs."""
    active: list[bool] | None = None
    """For every value and today, whether the score makes sense for the day.

    `None` means that the metric is always tracked.
    """

    def is_active(self, index: int) -> bool:
        """Check whether the score of the day with the index makes sense."""
        return self.active is None or (
            0 <= index < len(self.active) and self.active[index]
        )

    def get_r(self) -> float | None:
        if not self.is_active(len(self.values)):
            return None
        all_values = [*self.values, self.today]
        smoothed = make_ema(all_values, self.alpha)
        return compute_r(smoothed[-1], self.thresholds)

    def get_sort_r(self) -> float:
        """Get score for sorting: metrics without a score go last."""
        r: float | None = self.get_r()
        return math.inf if r is None else r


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
            (r for metric in self.metrics if (r := metric.get_r()) is not None),
            default=_MAX_R,
        )


@dataclass
class DashboardData:
    """Aggregated data returned by get_dashboard_data."""

    timestamp: str
    metrics: dict[str, MetricsSection]
    finished_books: list[tuple[datetime, Text]]
    """Books finished in the last 365 days with their finish days."""

    finished_books_this_year: list[tuple[datetime, Text]]
    """Books finished in the current calendar year with their finish days."""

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
            if metric_id.startswith("medication_") and metric_id.endswith(
                "_day"
            ):
                return _medication_day_extractor(
                    metric_id[len("medication_") : -len("_day")]
                )
            if metric_id.startswith("muscle_") and metric_id.endswith("_day"):
                return _muscle_extractor(
                    metric_id[len("muscle_") : -len("_day")]
                )
            return None

        finished: dict[Text, datetime] = {}
        finished_since: datetime = today_start - timedelta(days=_BOOKSHELF_DAYS)
        for i, (day, _, summary) in enumerate(days):
            if day > finished_since:
                for book in summary.finished_books:
                    finished[book] = day
            for metric_id in ids_to_extract:
                extractor = _get_extractor(metric_id)
                raw_values[metric_id].append(
                    extractor(summary) if extractor else 0.0
                )
            if day >= today_start:
                today_index = i
                break

        planned_values: dict[str, float] = {}
        if today_index is not None:
            planned_summary: Summary | None = _planned_summary(
                timeline, days[today_index][0]
            )
            if planned_summary:
                for metric_id in ids_to_extract:
                    extractor = _get_extractor(metric_id)
                    planned_values[metric_id] = (
                        extractor(planned_summary) if extractor else 0.0
                    )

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

                alpha: float = _get_alpha(metric_config)
                active: list[bool] | None = None
                if (periods := metric_config.get("periods")) and days:
                    active = get_active_days(
                        parse_periods(periods),
                        days[0][0].date(),
                        len(values) + 1,
                        alpha,
                    )

                def _lv(cfg: dict, key: str) -> float | None:
                    v = cfg.get(key)
                    days = cfg.get(f"{key}_days")
                    if days is not None:
                        if v is not None:
                            message = (
                                f"Metric `{cfg['id']}`: both `{key}` and"
                                f" `{key}_days` are set."
                            )
                            raise ValueError(message)
                        return _days_threshold(
                            key, float(days), _get_alpha(cfg)
                        )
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
                    sex: Literal["male", "female"] = (
                        "female" if sex_raw == "female" else "male"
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
                        alpha=alpha,
                        values=values,
                        today=round(today_value, 2),
                        thresholds=thresholds,
                        thresholds_series=series,
                        discrete_thresholds=discrete_thresholds,
                        display_settings=metric_config.get("display", {}),
                        planned_today=(
                            round(planned, 2)
                            if (planned := planned_values.get(metric_id))
                            is not None
                            and round(planned, 2) != round(today_value, 2)
                            else None
                        ),
                        active=active,
                    )
                )
            self.metrics[section_label] = section

        self.finished_books = sorted(
            ((day, book) for book, day in finished.items()),
            key=lambda x: x[0],
        )
        self.finished_books_this_year = [
            (day, book)
            for day, book in self.finished_books
            if day.year == today_start.year
        ]
        self.timestamp = now.isoformat()

    def get_metrics(self) -> list[MetricData]:
        x = []
        for section in self.metrics.values():
            x += section.metrics
        return x


def _planned_summary(timeline: Timeline, day: datetime) -> Summary | None:
    """Return the day summary as if all its planned events were done.

    Return `None` if there are no planned events for the day.
    """
    next_day: datetime = day + timedelta(days=1)
    if not any(
        event.is_planned and day <= event.time.get_lower() < next_day
        for event in [*timeline.events, *timeline.tasks]
    ):
        return None
    # Start earlier to count events that began on previous days.
    filter_ = Timeline.get_filter(day - timedelta(days=2), next_day)
    for point, _, summary in timeline.get_events_by_day(
        filter_, include_planned=True
    ):
        if point == day:
            return summary
    return None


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


def _medication_day_extractor(
    medication_id: str,
) -> Callable[[Summary], float]:
    return lambda s: 1.0 if medication_id.lower() in s.medicated else 0.0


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
    "alcohol": lambda s: s.alcohol,
    "smoking": lambda s: float(s.smoking),
    "major": lambda s: s.major / 3600,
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
    "muscle_shoulders/front": lambda s: float(
        s.muscle_groups.get("shoulders/front", 0)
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
    "muscle_arms/forearms": lambda s: float(
        s.muscle_groups.get("arms/forearms", 0)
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
    "muscle_legs/adductors": lambda s: float(
        s.muscle_groups.get("legs/adductors", 0)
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


HOUR_TO_CALORIES = [
    (12, 1000),
    (18, 2000),
    (23, 2600),
]
METRIC_GOAL_THRESHOLD = 3
METRIC_SOFT_MIN_THRESHOLD = 2
METRIC_HARD_MIN_THRESHOLD = 1


def safe_exercises(settings: Settings) -> set[str] | None:
    """Return commands of exercises marked as safe in settings.

    Returns `None` (show all exercises) if settings have no `exercises` list.
    Exercises absent from the list are considered not safe.
    """
    exercises: list[dict] | None = settings.get("exercises")
    if exercises is None:
        return None
    return {
        exercise["id"]
        for exercise in exercises
        if exercise.get("safety") == "safe"
    }


def print_dashboard_cli(timeline: Timeline, settings: Settings) -> None:
    """Print dashboard."""
    data: DashboardData = DashboardData(timeline, settings)
    column_width = 24
    content_w = column_width - 3

    def r_to_text(r: float) -> str:
        if r > METRIC_GOAL_THRESHOLD:
            return ""
        if r > METRIC_SOFT_MIN_THRESHOLD:
            return "!"
        if r > METRIC_HARD_MIN_THRESHOLD:
            return "!!"
        return "!!!"

    nutrition_metrics = data.metrics["Nutrition"]
    current_energy: float = 0.0
    for metric in sorted(nutrition_metrics.metrics, key=MetricData.get_sort_r):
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
        for metric in sorted(main_metrics.metrics, key=MetricData.get_sort_r):
            if metric.label in ("Teech", "Hair"):
                continue
            r = metric.get_r()
            if r and r < METRIC_SOFT_MIN_THRESHOLD:
                print(f"  - {metric.action} {r_to_text(r)}")
        print()

    sport_viewer: SportViewer = SportViewer(timeline, safe_exercises(settings))
    sport_metrics = data.metrics["Fitness"]
    home = []
    gym = []
    go_to_gym: bool = False
    sorted_metrics = sorted(sport_metrics.metrics, key=MetricData.get_sort_r)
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


_TREND_DAYS: int = 90
_HEATMAP_DAYS: int = 90
_SPARKLINE_DAYS: int = 14
_ATTENTION_THRESHOLD: float = 1.0
_MAX_ATTENTION_ITEMS: int = 14
_MAX_R: float = 3.0

_SYSTEM_RED: tuple[int, int, int] = (255, 59, 48)
_SYSTEM_ORANGE_RED: tuple[int, int, int] = (255, 120, 20)
_SYSTEM_ORANGE: tuple[int, int, int] = (255, 149, 0)
_SYSTEM_ORANGE_YELLOW: tuple[int, int, int] = (255, 170, 0)
_SYSTEM_YELLOW: tuple[int, int, int] = (255, 204, 0)
_SYSTEM_LIME: tuple[int, int, int] = (164, 214, 76)
_SYSTEM_GREEN: tuple[int, int, int] = (52, 199, 89)

_DISCRETE_R: dict[str, float] = {_GREEN: 3.0, _ORANGE: 1.5, _RED: 0.0}

DASHBOARD_CSS_PATH: Path = Path(__file__).parent / "dashboard.css"
DASHBOARD_JS_PATH: Path = Path(__file__).parent / "dashboard.js"


def _mix(
    a: tuple[int, int, int], b: tuple[int, int, int], t: float
) -> tuple[int, int, int]:
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


INACTIVE_COLOR: str = "var(--inactive, #cccccc)"
"""Color of days without a meaningful score, e.g. out of tracked periods.

Pages may redefine `--inactive`, e.g. for the dark mode.
"""


def r_color(r: float | None) -> str:
    """Map a health score (0 to 3) to a palette color."""
    if r is None or math.isnan(r):
        return INACTIVE_COLOR
    r = max(0.0, min(_MAX_R, r))
    if r < 1:
        rgb = _mix(_SYSTEM_RED, _SYSTEM_ORANGE_RED, r)
    elif r < 2:  # noqa: PLR2004
        rgb = _mix(_SYSTEM_ORANGE_YELLOW, _SYSTEM_YELLOW, r - 1)
    else:
        rgb = _mix(_SYSTEM_LIME, _SYSTEM_GREEN, r - 2)
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def daily_r(metric: MetricData, days: int) -> list[float | None]:
    """Health score of the metric for each of the last `days` days.

    The last element is today. `None` means there is no data for the day.
    """
    all_values: list[float] = [*metric.values, metric.today]
    count: int = len(all_values)
    result: list[float | None] = []

    if metric.discrete_thresholds is not None:
        for i in range(days):
            index = count - days + i
            if index < 0 or not metric.is_active(index):
                result.append(None)
            elif all_values[index] > 0:
                result.append(_MAX_R)
            else:
                color = discrete_color(
                    all_values[: index + 1], metric.discrete_thresholds
                )
                result.append(_DISCRETE_R.get(color))
        return result

    smoothed: list[float] = make_ema(all_values, metric.alpha)
    series = metric.thresholds_series
    for i in range(days):
        index = count - days + i
        if index < 0 or not metric.is_active(index):
            result.append(None)
        else:
            thresholds = (
                series[index]
                if series and index < len(series)
                else metric.thresholds
            )
            # Zero usually means nothing was logged, unless zero is the goal,
            # e.g. for smoking, or values below the goal are not punished,
            # e.g. for added sugar.
            if (
                smoothed[index] == 0.0
                and thresholds.goal != 0
                and (
                    thresholds.hard_min is not None
                    or thresholds.soft_min is not None
                )
            ):
                result.append(0.0)
            else:
                result.append(compute_r(smoothed[index], thresholds))
    return result


def _mean(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return sum(present) / len(present) if present else None


def _format_number(value: float) -> str:
    if value >= 100:  # noqa: PLR2004
        return f"{value:,.0f}".replace(",", " ")
    if value >= 10 or value == int(value):  # noqa: PLR2004
        return f"{value:.0f}"
    return f"{value:.2g}"


def _today_thresholds(metric: MetricData) -> Thresholds:
    """Return the thresholds the current day is scored against."""
    index: int = len(metric.values)
    series = metric.thresholds_series
    return (
        series[index] if series and index < len(series) else metric.thresholds
    )


def _today_html(metric: MetricData) -> str:
    """Return today's value as `value unit` with `value/goal unit` tooltip."""
    if not metric.display_settings.get("show_last_value", True):
        return ""
    value: str = _format_number(metric.today)
    goal: float | None = _today_thresholds(metric).goal
    goal_text = f"/{_format_number(goal)}" if goal is not None else ""
    unit = f" {escape(metric.unit)}" if metric.unit else ""
    return (
        f'<span title="{value}{goal_text}{unit}">'
        f"{value}<small>{unit}</small></span>"
    )


def _score_text(r: float | None) -> str:
    return "–" if r is None else f"{r:.1f}"


def heatmap_html(rs: list[float | None]) -> str:
    """Return a one-row heatmap strip, one cell per day.

    The last cell is today: it is wide and shows the current score.
    """
    past = rs[:-1]
    rects = "".join(
        f'<rect x="{i}" width="1.02" height="1" fill="{r_color(r)}"/>'
        for i, r in enumerate(past)
    )
    return (
        f'<span class="heat"><svg viewBox="0 0 {len(past)} 1"'
        f' preserveAspectRatio="none">{rects}</svg>'
        f'<span class="now num" style="background:{r_color(rs[-1])}">'
        f"{_score_text(rs[-1])}</span></span>"
    )


def chart_html(metric: MetricData, rs: list[float | None]) -> str:
    """Return a chart of the values the heatmap strip is colored by.

    Days are aligned with the strip: past days, then a wide slot for today.
    Bars are daily values, the line is the moving average colored with its
    score, and the band is the healthy range from soft min to soft max.
    """
    days: int = len(rs)
    all_values: list[float] = [*metric.values, metric.today]
    values: list[float] = all_values[-days:]
    smoothed: list[float] = make_ema(all_values, metric.alpha)[-days:]
    offset: int = days - len(values)  # Days before the first value.
    series = metric.thresholds_series
    first: int = len(all_values) - len(values)

    def thresholds(index: int) -> Thresholds:
        """Return thresholds for the value with the index in `values`."""
        position: int = first + index
        if series and position < len(series):
            return series[position]
        return metric.thresholds

    bands: list[tuple[float, float]] = [
        (ts.soft_min or 0.0, ts.soft_max if ts.soft_max is not None else 0.0)
        for ts in (thresholds(i) for i in range(len(values)))
    ]
    top: float = (
        max([*values, *smoothed, *(high for _, high in bands), 0.0]) * 1.1
    )
    if top <= 0 or not values:
        return ""
    height: float = 60.0

    def y(value: float) -> float:
        return height - max(0.0, min(value, top)) / top * height

    def svg(width: int, parts: list[str]) -> str:
        return (
            f'<svg viewBox="0 0 {width} {height:.0f}"'
            f' preserveAspectRatio="none">{"".join(parts)}</svg>'
        )

    def band(start: float, end: float, low: float, high: float) -> str:
        if high <= low:
            return ""
        return (
            f'<rect class="band" x="{start:.2f}" width="{end - start:.2f}"'
            f' y="{y(high):.2f}" height="{y(low) - y(high):.2f}"/>'
        )

    def bar(x: float, value: float, title: str) -> str:
        if value <= 0:
            return ""
        return (
            f'<rect class="day" x="{x + 0.15:.2f}" width="0.7"'
            f' y="{y(value):.2f}" height="{height - y(value):.2f}">'
            f"<title>{title}</title></rect>"
        )

    def line(
        x1: float, y1: float, x2: float, y2: float, r: float | None
    ) -> str:
        return (
            f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}"'
            f' stroke="{r_color(r)}"/>'
        )

    unit: str = f" {metric.unit}" if metric.unit else ""
    today: date = (
        datetime.now().astimezone() - timedelta(hours=DAY_THRESHOLD)
    ).date()

    def title(index: int) -> str:
        day: date = today - timedelta(days=len(values) - 1 - index)
        return escape(
            f"{day:%b %-d}: {_format_number(values[index])}{unit}"
            f" · average {_format_number(smoothed[index])}{unit}"
        )

    past_count: int = days - 1
    last: int = len(values) - 1
    past: list[str] = [
        band(offset + i, offset + i + 1, *bands[i]) for i in range(last)
    ]
    past += [bar(offset + i, values[i], title(i)) for i in range(last)]
    for i in range(last):
        # The line goes through the middle of days and reaches today's slot.
        x1: float = offset + i + 0.5
        x2: float = x1 + 1 if i < last - 1 else past_count
        past.append(
            line(x1, y(smoothed[i]), x2, y(smoothed[i + 1]), rs[offset + i + 1])
        )
    now: list[str] = [
        band(0, 1, *bands[last]),
        bar(0, values[last], title(last)),
        line(0, y(smoothed[last]), 1, y(smoothed[last]), rs[-1]),
    ]
    return (
        f'<span class="plot">{svg(past_count, past)}'
        f'<span class="now">{svg(1, now)}</span></span>'
        f'<span class="scale num"><span>{_format_number(top)}'
        f"<small>{escape(unit)}</small></span><span>0</span></span>"
    )


def sparkline_svg(metric: MetricData, color: str) -> str:
    """Return a small sparkline: daily bars, EMA line, and the goal line."""
    all_values: list[float] = [*metric.values, metric.today]
    smoothed: list[float] = make_ema(all_values, metric.alpha)
    values = all_values[-_SPARKLINE_DAYS:]
    smoothed = smoothed[-_SPARKLINE_DAYS:]
    count = len(values)
    if not count:
        return ""

    goals: list[float] = []
    if metric.thresholds_series:
        goals = make_ema(
            [ts.goal or ts.soft_min or 0.0 for ts in metric.thresholds_series],
            metric.alpha,
        )[-_SPARKLINE_DAYS:]
    elif metric.thresholds.goal is not None:
        goals = [metric.thresholds.goal] * count

    top = max([*values, *smoothed, *goals, 0.0]) * 1.08
    if top <= 0:
        return ""

    width, height = 100.0, 24.0
    step = width / count

    def y(value: float) -> float:
        return height - value / top * height

    parts: list[str] = [
        f'<svg class="spark" viewBox="0 0 {width:.0f} {height:.0f}"'
        f' preserveAspectRatio="none">'
    ]
    for i, value in enumerate(values):
        if value <= 0:
            continue
        opacity = 0.55 if i == count - 1 else 0.2
        parts.append(
            f'<rect x="{i * step + 0.3:.2f}" y="{y(value):.2f}"'
            f' width="{step - 0.6:.2f}" height="{height - y(value):.2f}"'
            f' fill="{color}" opacity="{opacity}"/>'
        )
    if goals:
        points = " ".join(
            f"{(i + 0.5) * step:.2f},{y(g):.2f}"
            for i, g in enumerate(goals[-count:])
        )
        parts.append(
            f'<polyline points="{points}" fill="none" stroke="var(--muted)"'
            ' stroke-width="1" stroke-dasharray="2 2"'
            ' vector-effect="non-scaling-stroke"/>'
        )
    points = " ".join(
        f"{(i + 0.5) * step:.2f},{y(v):.2f}" for i, v in enumerate(smoothed)
    )
    parts.append(
        f'<polyline points="{points}" fill="none" stroke="{color}"'
        ' stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"'
        ' vector-effect="non-scaling-stroke"/>'
    )
    parts.append("</svg>")
    return "".join(parts)


def bullet_html(metric: MetricData) -> str:
    """Return the average bar with a mark for today's value.

    The bar shows the moving average the score is computed from. It is split
    into pieces at hard and soft limits: a light gray track for every zone
    between limits, filled with the color of the score the average gives. A
    small white circle marks the goal, and a vertical line marks today's
    value. If planned events for today change
    the value, the value and the average as if they were done are drawn
    semi-transparent.
    """
    all_values: list[float] = [*metric.values, metric.today]
    average: float = make_ema(all_values, metric.alpha)[-1]
    planned: float | None = metric.planned_today
    planned_average: float | None = (
        make_ema([*metric.values, planned], metric.alpha)[-1]
        if planned is not None
        else None
    )
    thresholds: Thresholds = _today_thresholds(metric)
    limits: list[float] = [
        value
        for value in (
            thresholds.hard_min,
            thresholds.soft_min,
            thresholds.soft_max,
            thresholds.hard_max,
        )
        if value is not None
    ]
    goal: float | None = thresholds.goal

    top: float = (
        max(
            [
                *limits,
                goal or 0.0,
                metric.today,
                average,
                planned or 0.0,
                planned_average or 0.0,
            ]
        )
        * 1.1
    )
    if top <= 0:
        return ""

    def x(value: float) -> float:
        """Return the position of the value in percent of the width."""
        return max(0.0, min(value, top)) / top * 100

    edges: list[float] = sorted({0.0, top, *(v for v in limits if v > 0)})

    def fraction(value: float, start: float, end: float) -> float:
        """Return the part of the zone from start to end below the value."""
        return max(0.0, min(1.0, (value - start) / (end - start)))

    is_active: bool = metric.is_active(len(metric.values))

    def color(value: float) -> str:
        if not is_active:
            return INACTIVE_COLOR
        return (
            r_color(compute_r(value, thresholds)) if limits else "var(--text)"
        )

    def mark(value: float, start: float, end: float, class_: str) -> str:
        # The mark is drawn in the zone it falls into, so its position
        # accounts for gaps between zones.
        if not start <= value < end:
            return ""
        return (
            f'<span class="{class_}" style="left:'
            f'{fraction(value, start, end) * 100:.2f}%"></span>'
        )

    def bar(value: float, start: float, end: float, class_: str) -> str:
        return (
            f'<span class="{class_}" style="width:'
            f"{fraction(value, start, end) * 100:.2f}%;"
            f'background:{color(value)}"></span>'
        )

    zones: list[str] = []
    for start, end in itertools.pairwise(edges):
        parts: list[str] = []
        # Planned values are drawn first, under the current ones.
        if planned_average is not None:
            parts.append(bar(planned_average, start, end, "fill planned"))
        parts.append(bar(average, start, end, "fill"))
        if goal is not None:
            parts.append(mark(goal, start, end, "goal"))
        if planned is not None:
            parts.append(mark(planned, start, end, "mark planned"))
        parts.append(mark(metric.today, start, end, "mark"))
        zones.append(
            f'<span style="flex-grow:{x(end) - x(start):.3f}">'
            f"{''.join(parts)}</span>"
        )

    title = (
        f"Today {_format_number(metric.today)}"
        f" · average {_format_number(average)}"
        + (f" · goal {_format_number(goal)}" if goal is not None else "")
        + (f" {escape(metric.unit)}" if metric.unit else "")
        + (
            f"&#10;Planned {_format_number(planned)}"
            f" · average {_format_number(planned_average)}"
            if planned is not None and planned_average is not None
            else ""
        )
    )
    return (
        f'<span class="bullet" title="{title}">'
        f'<span class="bar">{"".join(zones)}</span></span>'
    )


def _ring_svg(score: float | None) -> str:
    radius = 20.0
    circumference = 2 * math.pi * radius
    fraction = 0.0 if score is None else max(0.0, min(1.0, score / _MAX_R))
    text = "–" if score is None else f"{score:.1f}"
    return (
        '<svg width="48" height="48" viewBox="0 0 48 48">'
        f'<circle cx="24" cy="24" r="{radius}" fill="none"'
        ' stroke="var(--empty)" stroke-width="5"/>'
        f'<circle cx="24" cy="24" r="{radius}" fill="none"'
        f' stroke="{r_color(score)}" stroke-width="5" stroke-linecap="round"'
        f' stroke-dasharray="{fraction * circumference:.2f}'
        f' {circumference:.2f}" transform="rotate(-90 24 24)"/>'
        '<text x="24" y="28.5" text-anchor="middle" font-size="13"'
        ' font-weight="600" fill="currentColor"'
        f' class="num">{text}</text></svg>'
    )


def _trend_svg(trend: list[float | None], color: str) -> str:
    """Return the section's average-score trend with r = 1 and r = 2 guides."""
    width, height = 100.0, 30.0
    step = width / max(1, len(trend) - 1)

    def y(r: float) -> float:
        return height - min(_MAX_R, r) / _MAX_R * height

    path: list[str] = []
    pen_down = False
    for i, r in enumerate(trend):
        if r is None:
            pen_down = False
            continue
        path.append(f"{'L' if pen_down else 'M'}{i * step:.2f},{y(r):.2f}")
        pen_down = True
    guides = "".join(
        f'<line x1="0" x2="{width:.0f}" y1="{y(level):.2f}" y2="{y(level):.2f}"'
        ' stroke="var(--sep)" stroke-width="1"'
        ' vector-effect="non-scaling-stroke"/>'
        for level in (1.0, 2.0)
    )
    return (
        f'<svg class="trend" viewBox="0 0 {width:.0f} {height:.0f}"'
        f' preserveAspectRatio="none">{guides}'
        f'<path d="{" ".join(path)}" fill="none" stroke="{color}"'
        ' stroke-width="1.75" stroke-linejoin="round"'
        ' vector-effect="non-scaling-stroke"/></svg>'
    )


def _exercises_html(sport_viewer: SportViewer, group: str) -> str:
    """Return exercises for the muscle group available at any place."""
    ratios: dict[str, float] = {}
    for place in sport_viewer.places:
        for name, ratio in sport_viewer.by_group[group][place.id].items():
            ratios[name] = max(ratio, ratios.get(name, 0.0))
    if not ratios:
        return ""
    links = ", ".join(
        f'<a href="#ex-{sport_viewer.name_to_command[name]}"'
        f' style="opacity:{max(0.4, ratio):.2f}">{escape(name)}</a>'
        for name, ratio in sorted(ratios.items(), key=lambda x: (-x[1], x[0]))
    )
    return f'<div class="exercises">{links}</div>'


MUSCLES_SVG_PATH: Path = Path(__file__).parent / "muscles.svg"
"""Muscle shapes, editable in Inkscape. See the comment in the file."""

_SVG_NAMESPACE: str = "{http://www.w3.org/2000/svg}"


@dataclass
class BodyShape:
    """Shape of the left half of a body figure, mirrored for the right half."""

    path: str
    """SVG path commands in a 100 × 210 figure."""

    group: str | None = None
    """Muscle group, e.g. `chest/upper`, or `None` for a body part."""

    transform: str = ""
    """SVG transform of the path, if any."""


@functools.cache
def load_body_shapes() -> dict[str, list[BodyShape]]:
    """Load shapes of the front and back figures from `muscles.svg`.

    Body parts go first so that muscles are drawn over them.
    """
    root = ET.parse(MUSCLES_SVG_PATH).getroot()  # noqa: S314
    elements = {element.get("id"): element for element in root.iter()}
    shapes: dict[str, list[BodyShape]] = {}
    for view in ("front", "back"):
        shapes[view] = []
        for kind in ("parts", "muscles"):
            container = elements.get(f"{view}-{kind}")
            if container is None:
                message = f"No `{view}-{kind}` group in `{MUSCLES_SVG_PATH}`."
                raise ValueError(message)
            for path in container.iter(f"{_SVG_NAMESPACE}path"):
                group: str | None = None
                if kind == "muscles":
                    # `front-core-abs-2` is the second shape of `core/abs`.
                    name: str = path.get("id", "").removeprefix(f"{view}-")
                    name = re.sub(r"-\d+$", "", name)
                    group = name.replace("-", "/", 1)
                shapes[view].append(
                    BodyShape(
                        path.get("d", ""), group, path.get("transform", "")
                    )
                )
    return shapes


def _muscle_map_html(
    section: MetricsSection, rs: dict[str, list[float | None]]
) -> str:
    """Return front and back body figures with muscles colored by score.

    Body parts and muscles without a metric are drawn in gray.
    """
    labels: dict[str, str] = {}
    scores: dict[str, float | None] = {}
    for metric in section.metrics:
        if metric.key.startswith("muscle_") and metric.key.endswith("_day"):
            group = metric.key.removeprefix("muscle_").removesuffix("_day")
            labels[group] = metric.label
            scores[group] = rs[metric.key][-1]
    if not scores:
        return ""

    def figure(shapes: list[BodyShape], name: str) -> str:
        parts: list[str] = [
            f'<svg class="body" viewBox="5 22 90 184" aria-label="{name}">'
        ]
        for shape in shapes:
            attributes: str
            title: str = ""
            if shape.group is None:
                attributes = ' class="part"'
            elif shape.group not in scores:
                attributes = ' class="muscle"'
            else:
                score: float | None = scores[shape.group]
                attributes = f' fill="{r_color(score)}"'
                title = (
                    f"<title>{escape(labels[shape.group])}: "
                    f"{_score_text(score)}</title>"
                )
            for transform in (
                shape.transform,
                f"matrix(-1 0 0 1 100 0) {shape.transform}".strip(),
            ):
                transform_attribute: str = (
                    f' transform="{escape(transform)}"' if transform else ""
                )
                parts.append(
                    f'<path d="{escape(shape.path)}"{attributes}'
                    f"{transform_attribute}>{title}</path>"
                )
        parts.append("</svg>")
        return "".join(parts)

    shapes: dict[str, list[BodyShape]] = load_body_shapes()
    return (
        '<div class="muscles">'
        f"{figure(shapes['front'], 'Front')}{figure(shapes['back'], 'Back')}"
        "</div>"
    )


def _section_html(
    section: MetricsSection,
    rs_by_metric: dict[str, list[float | None]],
    score: float | None,
    sport_viewer: SportViewer,
) -> str:
    show_graphs = bool(section.display_settings.get("show_graphs", True))
    show_heatmap = bool(section.display_settings.get("show_hystogram", True))

    columns: list[str] = ["minmax(66px, 120px)"]
    if show_graphs:
        columns.append("84px")
    if show_heatmap:
        columns.append("1fr")
    columns.append("minmax(44px, 80px)")
    if not show_heatmap:
        columns.append("32px")
    columns.append("50px")
    cols = " ".join(columns)

    end: datetime = datetime.now().astimezone() - timedelta(hours=DAY_THRESHOLD)
    start: datetime = end - timedelta(days=_HEATMAP_DAYS - 1)
    axis: list[str] = ["<span></span>"]
    if show_graphs:
        axis.append(f"<span>{_SPARKLINE_DAYS} days</span>")
    if show_heatmap:
        axis.append(
            f'<span class="span"><span>{start:%b %-d}</span>'
            f"<span>{end:%b %-d}</span></span>"
        )
    axis.append("<span>Avg · today</span>")
    if not show_heatmap:
        axis.append('<span class="r">Score</span>')
    axis.append('<span class="today">Value</span>')

    # Cells before the heatmap column, for aligning charts with it.
    chart_column: int = 2 if show_graphs else 1

    def current(metric: MetricData) -> float:
        value = rs_by_metric[metric.key][-1]
        return value if value is not None else _MAX_R

    rows: list[str] = []
    for metric in sorted(section.metrics, key=current):
        rs = rs_by_metric[metric.key]
        r = rs[-1]
        color = r_color(r)
        cells: list[str] = [
            f'<span class="label" title="{escape(metric.action or "")}">'
            f"{escape(metric.label)}</span>"
        ]
        if show_graphs:
            cells.append(sparkline_svg(metric, color))
        if show_heatmap:
            cells.append(heatmap_html(rs))
        cells.append(bullet_html(metric))
        if not show_heatmap:
            cells.append(f'<span class="r num">{_score_text(r)}</span>')
        cells.append(f'<span class="today num">{_today_html(metric)}</span>')
        row = "".join(cells)

        exercises = ""
        if metric.key.startswith("muscle_") and metric.key.endswith("_day"):
            group = metric.key.removeprefix("muscle_").removesuffix("_day")
            exercises = _exercises_html(sport_viewer, group)
        if exercises:
            row = (
                f'<details class="metric"><summary class="row">{row}</summary>'
                f"{exercises}</details>"
            )
        else:
            row = f'<div class="row">{row}</div>'
        if show_heatmap and (chart := chart_html(metric, rs)):
            # Shown by clicking the heatmap strip.
            row += (
                '<div class="row chart" hidden>'
                f"{'<span></span>' * chart_column}{chart}</div>"
            )
        rows.append(f'<div class="metric-block">{row}</div>')

    score_text = "" if score is None else f"{score:.2f}"
    return (
        f'<section class="card section" style="--cols:{cols}">'
        f"<h2>{escape(section.label)}"
        f'<span class="score num" style="color:{r_color(score)}">'
        f"{score_text}</span></h2>"
        f"{_muscle_map_html(section, rs_by_metric)}"
        f'<div class="row axis">{"".join(axis)}</div>'
        f"{''.join(rows)}</section>"
    )


def _book_pages(book: Text) -> str:
    return str(int(book.volume)) if book.volume else ""


def _books_html(finished: list[tuple[datetime, Text]]) -> str:
    """Return a card with books finished in the current year, newest first."""
    if not finished:
        return ""
    year: int = finished[-1][0].year
    pages: int = sum(int(book.volume or 0) for _, book in finished)
    rows: str = "".join(
        f'<div class="row book"><span class="muted num">{day:%b %-d}</span>'
        f'<span class="label">{escape(book.title or book.id or "")}'
        + (
            f' <span class="muted">{escape(book.author)}</span>'
            if book.author
            else ""
        )
        + f'</span><span class="today num">{_book_pages(book)}'
        + ("<small> p</small>" if book.volume else "")
        + "</span></div>"
        for day, book in reversed(finished)
    )
    count: int = len(finished)
    return (
        '<section class="card section books"'
        ' style="--cols:48px minmax(0, 1fr) 64px">'
        f"<h2>Books finished in {year}"
        f'<span class="score num muted">{count}'
        f" book{'s' if count != 1 else ''} · {pages} p</span></h2>"
        f"{rows}</section>"
    )


# Book cloth colors for the bookshelf: (cloth, gilt bands).
_SPINE_COLORS: list[tuple[str, str]] = [
    ("#2c3e63", "#f2e6c9"),  # Navy.
    ("#7a2e3a", "#f4e3c3"),  # Burgundy.
    ("#2f5d50", "#efe4c8"),  # Forest green.
    ("#c9a227", "#2b2414"),  # Mustard.
    ("#2a7f8e", "#f3f0e6"),  # Teal.
    ("#5b3a6b", "#f1e2c6"),  # Plum.
    ("#3a3a3c", "#e9d8a6"),  # Charcoal.
    ("#b5523b", "#fbefe0"),  # Terracotta.
    ("#d8c8a8", "#3b3226"),  # Sand.
    ("#5a6b7b", "#f4f1ea"),  # Slate.
    ("#6b7b3a", "#f6efd9"),  # Olive.
    ("#c77d8a", "#fff7f2"),  # Dusty rose.
]
_SHELF_PAGES: int = 7200
"""Number of pages that fill one shelf."""
_MIN_SPINE_PAGES: int = 40
"""Thinner books are drawn as if they had this many pages."""
_ONE_LINE_PAGES: int = 150
"""Books with fewer pages have no title lines on the spine."""
_TWO_LINES_PAGES: int = 250
"""Books with fewer pages have at most one title line on the spine."""


def _title_lines_html(number: int, pages: float) -> str:
    """Return one or two vertical lines imitating the title on a spine.

    Lines are vertically centered. Their number, length, and thickness are
    pseudo-random but stable for the given number.
    """
    if pages < _ONE_LINE_PAGES:
        return ""
    rng = random.Random(number)
    count: int = 1 if pages < _TWO_LINES_PAGES else rng.choice((1, 2, 2))
    lengths: list[float] = [rng.uniform(35, 60)]
    if count == 2:  # noqa: PLR2004
        lengths.append(lengths[0] * rng.uniform(0.4, 0.85))
    lines: str = "".join(
        f'<span style="height:{length:.0f}%;width:{width}px"></span>'
        for length, width in zip(
            lengths, (rng.choice((2, 2.5)), 1.5), strict=False
        )
    )
    return f'<span class="title">{lines}</span>'


def _book_hash(book: Text) -> int:
    """Return a stable pseudo-random number for the book."""
    key: str = book.id or book.title or ""
    return int.from_bytes(hashlib.md5(key.encode()).digest()[:4], "big")  # noqa: S324


def _bookshelf_html(finished: list[tuple[datetime, Text]]) -> str:
    """Return a card with finished books drawn as spines on shelves.

    Spine width is proportional to the number of pages, height and color are
    pseudo-random but stable for every book.
    """
    if not finished:
        return ""

    shelves: list[list[str]] = [[]]
    filled: float = 0.0
    for day, book in finished:
        pages: float = max(book.volume or 0.0, _MIN_SPINE_PAGES)
        if filled and filled + pages > _SHELF_PAGES:
            shelves.append([])
            filled = 0.0
        filled += pages

        number: int = _book_hash(book)
        height: float = 72 + (number % 1000) / 1000 * 28
        background, color = _SPINE_COLORS[(number >> 10) % len(_SPINE_COLORS)]
        title: str = escape(book.title or book.id or "")
        tooltip: str = (
            f"{title} · {_book_pages(book)} p · finished {day:%b %-d}"
            if book.volume
            else f"{title} · finished {day:%b %-d}"
        )
        shelves[-1].append(
            f'<span class="spine" title="{tooltip}" style="'
            f"width:{pages / _SHELF_PAGES * 100:.2f}%;height:{height:.0f}%;"
            f'background-color:{background};color:{color}">'
            f"{_title_lines_html(number, pages)}</span>"
        )

    return (
        '<section class="card section bookshelf">'
        "<h2>Bookshelf of the last year"
        f'<span class="score num muted">{len(finished)} books</span></h2>'
        + "".join(
            f'<div class="shelf">{"".join(spines)}</div>' for spines in shelves
        )
        + "</section>"
    )


_EXPIRES_SOON_DAYS: int = 90
"""Medications expiring sooner than this are highlighted."""
_DAYS_PER_MONTH: float = 30.44
_DAYS_PER_YEAR: float = 365.25


def current_medications(
    timeline: Timeline,
) -> list[tuple[Medication, datetime]]:
    """Return medications in use with the end of their expiration period.

    Retired medications are skipped. If expiration is given as a month, the
    medication is considered valid until the end of that month. Medications
    are sorted by expiration, soonest first.
    """
    result: list[tuple[Medication, datetime]] = [
        (thing, upper)
        for thing in timeline.objects.objects.values()
        if (
            isinstance(thing, Medication)
            and not thing.retired
            and thing.expired is not None
            and (upper := thing.expired.get_upper()) is not None
        )
    ]
    return sorted(result, key=lambda x: x[1])


def _expiration_date(medication: Medication) -> str:
    """Format expiration with the precision it was given with."""
    moment = medication.expired
    if moment is None or moment.year is None:
        return ""
    if moment.month is None:
        return f"{moment.year:04d}"
    if moment.day is None:
        return f"{moment.year:04d}-{moment.month:02d}"
    return f"{moment.year:04d}-{moment.month:02d}-{moment.day:02d}"


def _humanize_days(days: float) -> str:
    days = abs(days)
    if days < 2 * _DAYS_PER_MONTH:
        return f"{days:.0f} d"
    if days < 2 * _DAYS_PER_YEAR:
        return f"{days / _DAYS_PER_MONTH:.0f} mo"
    return f"{days / _DAYS_PER_YEAR:.1f} y"


def _expires_in(days: float) -> str:
    if days < 0:
        return f"expired {_humanize_days(days)} ago"
    return f"in {_humanize_days(days)}"


def _medications_html(
    medications: list[tuple[Medication, datetime]], now: datetime
) -> str:
    """Return a card with current medications and their expiration."""
    if not medications:
        return ""
    rows: list[str] = []
    expired_count: int = 0
    for medication, upper in medications:
        days: float = (upper - now).total_seconds() / 86400
        color: str = ""
        if days < 0:
            expired_count += 1
            color = r_color(0.0)
        elif days < _EXPIRES_SOON_DAYS:
            color = r_color(1.0)
        style = f' style="color:{color}"' if color else ""
        title = escape(medication.title or medication.id or "")
        storage = (
            f"{title} · store at {escape(medication.temperature)}"
            if medication.temperature
            else title
        )
        dot: str = medication.color.hex_l if medication.color else "#8e8e93"
        rows.append(
            f'<div class="row"><span class="label" title="{storage}">'
            f'<i style="background:{dot}"></i>{title}</span>'
            f'<span class="today num"{style}>{_expires_in(days)}</span></div>'
        )
    summary: str = (
        f"{expired_count} expired"
        if expired_count
        else f"{len(medications)} items"
    )
    return (
        '<section class="card section medications"'
        ' style="--cols:minmax(0, 1fr) 124px">'
        f'<h2>Medications<span class="score num muted">{summary}</span></h2>'
        f"{''.join(rows)}</section>"
    )


_WEIGHT_DAYS: int = 365
"""Period shown on the weight chart."""
_WEIGHT_WINDOWS: tuple[int, int] = (14, 30)
"""Moving average windows in days: short and long."""


@dataclass
class WeightData:
    """Body weight measurements with moving averages."""

    points: list[tuple[datetime, float]]
    """Measurements in kilograms, sorted by time."""

    short: list[tuple[datetime, float]]
    """Moving average with the short window."""

    long: list[tuple[datetime, float]]
    """Moving average with the long window."""

    underweight: float | None
    """Mass in kilograms that corresponds to the underweight BMI."""

    height: float | None
    """Height in meters."""

    def __init__(
        self, timeline: Timeline, settings: Settings, now: datetime
    ) -> None:
        start: datetime = now - timedelta(days=_WEIGHT_DAYS)
        self.points = [
            (moment, value)
            for moment, value in WeightViewer(timeline, settings).collect()
            if moment >= start
        ]
        self.short, self.long = (
            WeightViewer.moving_average(self.points, window)
            for window in _WEIGHT_WINDOWS
        )
        height = settings.get("height")
        self.height = float(height) / 100 if height else None
        self.underweight = (
            UNDERWEIGHT_BMI * self.height**2 if self.height else None
        )

    def bmi(self) -> float | None:
        """Return BMI for the latest long moving average."""
        if not self.long or not self.height:
            return None
        return self.long[-1][1] / self.height**2


def _weight_html(weight: WeightData, now: datetime) -> str:
    """Return a card with the weight chart.

    Dots are measurements, lines are moving averages, the dashed line is the
    underweight limit.
    """
    if len(weight.points) < 2:  # noqa: PLR2004
        return ""

    width, height = 400.0, 150.0
    left, right, top, bottom = 24.0, 398.0, 6.0, 132.0

    values: list[float] = [value for _, value in weight.points]
    if weight.underweight is not None:
        values.append(weight.underweight)
    low: float = math.floor(min(values) - 0.5)
    high: float = math.ceil(max(values) + 0.5)
    start: datetime = weight.points[0][0]
    period: float = max(1.0, (now - start).total_seconds())

    def x(moment: datetime) -> float:
        return left + (moment - start).total_seconds() / period * (right - left)

    def y(value: float) -> float:
        return bottom - (value - low) / (high - low) * (bottom - top)

    def line(points: list[tuple[datetime, float]], style: str) -> str:
        coordinates = " ".join(f"{x(t):.1f},{y(v):.1f}" for t, v in points)
        return f'<polyline points="{coordinates}" fill="none" {style}/>'

    step: int = max(1, round((high - low) / 4))
    parts: list[str] = [
        f'<svg class="weight" viewBox="0 0 {width:.0f} {height:.0f}">'
    ]
    parts += [
        f'<line x1="{left}" x2="{right}" y1="{y(tick):.1f}"'
        f' y2="{y(tick):.1f}" stroke="var(--sep)"/>'
        f'<text x="{left - 5}" y="{y(tick) + 3:.1f}" text-anchor="end">'
        f"{tick}</text>"
        for tick in range(int(low), int(high) + 1, step)
    ]
    if weight.underweight is not None:
        limit = y(weight.underweight)
        parts.append(
            f'<line x1="{left}" x2="{right}" y1="{limit:.1f}" y2="{limit:.1f}"'
            f' stroke="{r_color(0.0)}" stroke-dasharray="3 3"/>'
            f'<text x="{left + 3}" y="{limit - 3:.1f}"'
            f' style="fill:{r_color(0.0)}">BMI {UNDERWEIGHT_BMI}</text>'
        )
    parts += [
        f'<circle cx="{x(t):.1f}" cy="{y(v):.1f}" r="1.6" class="dot"/>'
        for t, v in weight.points
    ]
    parts.append(
        line(
            weight.short,
            'stroke="var(--link)" stroke-width="1.2" opacity="0.45"',
        )
    )
    parts.append(
        line(
            weight.long,
            'stroke="var(--link)" stroke-width="1.75" stroke-linejoin="round"',
        )
    )
    parts.append(
        f'<text x="{left}" y="{height - 4}">{start:%b %-d}</text>'
        f'<text x="{right}" y="{height - 4}" text-anchor="end">'
        f"{now:%b %-d}</text></svg>"
    )

    latest: float = weight.points[-1][1]
    bmi: float | None = weight.bmi()
    summary: str = f"{latest:.1f} kg" + (
        f" · BMI {bmi:.1f}" if bmi is not None else ""
    )
    short, long = _WEIGHT_WINDOWS
    return (
        '<section class="card section">'
        f'<h2>Weight<span class="score num muted">{summary}</span></h2>'
        f"{''.join(parts)}"
        '<div class="legend"><span><i class="dot"></i>measurement</span>'
        f'<span><i class="short"></i>{short}-day average</span>'
        f'<span><i class="long"></i>{long}-day average</span></div>'
        "</section>"
    )


def _days_bar(days: int, total: int, opacity: float) -> str:
    return (
        '<span class="days-bar"><span style="width:'
        f'{days / total * 100:.1f}%;opacity:{opacity}"></span></span>'
    )


def _year_so_far(now: datetime) -> tuple[date, date]:
    """Return the first day of the current calendar year and the current day."""
    today: date = (now - timedelta(hours=DAY_THRESHOLD)).date()
    return date(today.year, 1, 1), today


def _places_html(places: list[CountryDays], start: date, end: date) -> str:
    """Return a card with days spent in countries and cities in the period.

    A day is counted for every place visited on that day, so numbers may add
    up to more than the number of days in the period.
    """
    if not places:
        return ""
    year: int = start.year
    total: int = (end - start).days + 1
    rows: list[str] = []
    city_count: int = 0
    for country in places:
        days = len(country.dates)
        cities = sorted(
            country.cities.items(), key=lambda x: (-len(x[1]), x[0])
        )
        city_count += len(cities)
        # A country with one city where all the days were spent needs no
        # breakdown, the city is shown next to the country.
        only_city: str | None = None
        if len(cities) == 1 and len(cities[0][1]) == days:
            only_city = cities[0][0]
        label: str = escape(country.country)
        if only_city and only_city != country.country:
            label += f' <span class="muted">{escape(only_city)}</span>'
        rows.append(
            f'<div class="row"><span class="label">{label}</span>'
            f"{_days_bar(days, total, 1.0)}"
            f'<span class="today num">{days}<small> d</small></span></div>'
        )
        if only_city:
            continue
        rows += [
            f'<div class="row city"><span class="label muted">{escape(city)}'
            f"</span>{_days_bar(len(dates), total, 0.4)}"
            f'<span class="today num muted">{len(dates)}<small> d</small>'
            "</span></div>"
            for city, dates in cities
        ]
    return (
        '<section class="card section places"'
        ' style="--cols:minmax(0, 1fr) minmax(60px, 120px) 48px">'
        f"<h2>Places in {year}"
        f'<span class="score num muted">{len(places)} countries · '
        f"{city_count} cities</span></h2>"
        f"{''.join(rows)}</section>"
    )


_LANGUAGE_MIN_HOURS: float = 1.0
"""Languages with less total time are not shown."""
_LANGUAGE_COLLAPSED_HOURS: float = 20.0
"""Languages with less total time are collapsed by default."""


def _text_on(color: Color) -> str:
    """Return readable text color on the background color."""
    luminance: float = (
        0.299 * color.red + 0.587 * color.green + 0.114 * color.blue
    )
    return "#1d1d1f" if luminance > 0.6 else "#ffffff"  # noqa: PLR2004


def language_data(timeline: Timeline) -> LanguageMethodServiceData:
    """Return all-time language learning data for not native languages."""
    summary: Summary = timeline.get_summary()
    languages: set[Language] = {
        language
        for language in (
            set(summary.listen)
            | set(summary.read)
            | set(summary.watch)
            | set(summary.learn_language)
        )
        if language and language not in _KNOWN_LANGUAGES
    }
    return LanguageLearningViewer(timeline).construct_data(None, languages)


def _shown_languages(data: LanguageMethodServiceData) -> list[Language]:
    """Return languages with enough time, the most studied first."""
    return [
        language
        for language in reversed(data.get_languages())
        if data.totals[language] / SECONDS_IN_HOUR >= _LANGUAGE_MIN_HOURS
    ]


def _format_hours(seconds: float) -> str:
    minutes: int = round(seconds / 60)
    return f"{minutes // 60}:{minutes % 60:02d}"


def _languages_html(data: LanguageMethodServiceData) -> str:
    """Return a full-width card with time spent on each language.

    The upper bar is split by services, the lower one by methods. Bar lengths
    share one scale.
    """
    languages: list[Language] = _shown_languages(data)
    if not languages:
        return ""
    top: float = max(data.totals[language] for language in languages)

    def width(seconds: float) -> str:
        """Return CSS width of a segment proportional to its time.

        Gaps between segments are drawn inside segments, so bar lengths are
        exactly proportional to time.
        """
        return f"{seconds / top * 100:.3f}%"

    def segment(
        seconds: float, color: Color, name: str, method: str | None
    ) -> str:
        """Return a segment of a service bar."""
        duration: str = _format_hours(seconds)
        title: str = escape(
            f"{name} · {method} · {duration}"
            if method
            else f"{name} · {duration}"
        )
        label: str = ""
        if method is not None:
            label = (
                f'<span data-long="{escape(name)}, {duration}"'
                f' data-short="{escape(name)}"></span>'
            )
        return (
            f'<span style="width:{width(seconds)};background:{color.hex_l};'
            f'color:{_text_on(color)}" title="{title}">{label}</span>'
        )

    rows: list[str] = []
    for language in languages:
        services: list[str] = []
        method_bars: list[str] = []
        for method in methods:
            by_service = data.data[language][method]
            service_seconds: list[tuple[Service, float]] = [
                (service, seconds)
                for service, seconds in sorted(
                    by_service.items(), key=lambda x: -x[1]
                )
                if seconds
            ]
            if not service_seconds:
                continue
            method_bars.append(
                f'<span style="width:'
                f"{width(sum(seconds for _, seconds in service_seconds))};"
                f'background:{method.color.hex_l}" title="'
                f"{escape(method.name)} · "
                f'{_format_hours(sum(by_service.values()))}"></span>'
            )
            for service, seconds in service_seconds:
                name: str = (
                    service.name
                    if service.name and service.id != "unknown"
                    else method.name
                )
                services.append(
                    segment(
                        seconds,
                        service.color or method.color,
                        name,
                        method.name,
                    )
                )
        rows.append(
            '<div class="language">'
            f'<span class="label">{escape(language.to_string())}'
            f'<span class="muted num">'
            f"{_format_hours(data.totals[language])}</span></span>"
            f'<span class="bars"><span class="services">{"".join(services)}'
            f'</span><span class="methods">{"".join(method_bars)}</span>'
            "</span></div>"
        )

    # Languages are sorted by time, the rest of them are collapsed.
    shown_count: int = sum(
        data.totals[language] / SECONDS_IN_HOUR >= _LANGUAGE_COLLAPSED_HOURS
        for language in languages
    )
    collapsed: str = ""
    if hidden := languages[shown_count:]:
        hidden_hours: float = (
            sum(data.totals[language] for language in hidden) / SECONDS_IN_HOUR
        )
        collapsed = (
            '<details class="more-languages"><summary>'
            f"{len(hidden)} more language{'s' if len(hidden) != 1 else ''}"
            f" under {_LANGUAGE_COLLAPSED_HOURS:g} h"
            f'<span class="muted num"> · {hidden_hours:.0f} h</span>'
            f"</summary>{''.join(rows[shown_count:])}</details>"
        )

    legend: str = "".join(
        f'<span><i style="background:{method.color.hex_l}"></i>'
        f"{escape(method.name)}</span>"
        for method in methods
    )
    total: float = sum(data.totals[language] for language in languages)
    return (
        '<section class="card section languages">'
        "<h2>Languages"
        f'<span class="score num muted">all time · '
        f"{total / SECONDS_IN_HOUR:.0f} h</span></h2>"
        f'<div class="legend">{legend}</div>'
        f"{''.join(rows[:shown_count])}{collapsed}</section>"
    )


class TaskMarker(Enum):
    """Task marker written after `[ ]`, e.g. `[ ] <!> call the bank`.

    Members are declared in the order tasks are shown.
    """

    IMPORTANT = "<!>"
    """Very important task."""

    URGENT = "<*>"
    """Time-sensitive task that should be done today."""

    PROMISED = "<.>"
    """Task promised to another person."""

    @property
    def order(self) -> int:
        """Position in the task list, marked tasks go first."""
        return list(TaskMarker).index(self)

    @property
    def description(self) -> str:
        """Short human-readable description."""
        return {
            TaskMarker.IMPORTANT: "important",
            TaskMarker.URGENT: "time-sensitive, should be done today",
            TaskMarker.PROMISED: "promised to someone",
        }[self]


_TASK_MARKERS: dict[str, TaskMarker] = {
    marker.value: marker for marker in TaskMarker
}
_HTML_TAG_PATTERN: re.Pattern = re.compile(r"<[^>]+>")


@dataclass
class Task:
    """Task for the day: unfinished (`[ ]`) or done (`[x]`)."""

    html: str
    """Task as HTML, without tags."""

    marker: TaskMarker | None = None
    """Task marker if specified."""

    time: str = ""
    """Planned time if specified."""

    repeat: str = ""
    """Repetition, e.g. `every day`."""

    comment: str = ""
    """Comment after `--`."""

    is_scheduled: bool = False
    """Whether the event is planned with `>>>`."""

    is_done: bool = False
    """Whether the task is marked as done with `[x]`."""

    def to_text(self) -> str:
        """Return the task as plain text."""
        return unescape(_HTML_TAG_PATTERN.sub("", self.html))


def today_tasks(timeline: Timeline, today: date) -> list[Task]:
    """Return tasks for the day.

    Events planned with `>>>` go first, then unfinished tasks by their
    markers, then tasks done with `[x]`.

    Tasks are taken for the calendar date: the day in the log starts when it
    is written, not at `DAY_THRESHOLD`.
    """
    tasks: list[Task] = []
    scheduled: set[int] = {id(event) for event in timeline.tasks}
    for event in [*timeline.get_events(), *timeline.tasks]:
        if event.time.get_lower().date() != today:
            continue
        # Marker and comment are not parsed into the event.
        command: str = event.source[0] if event.source else ""
        is_done: bool = (
            event.is_task
            and not event.is_planned
            and command.lstrip().startswith("[x]")
        )
        if not event.is_planned and not is_done:
            continue
        task = Task(
            event.to_html(timeline.objects, exclude={"tags"}),
            is_scheduled=id(event) in scheduled,
            is_done=is_done,
        )
        task.repeat = ", ".join(
            tag.replace("_", " ") for tag in sorted(event.tags)
        )
        if not event.time.is_assumed:
            start: datetime = event.time.get_lower()
            end: datetime | None = (
                event.time.end.get_lower() if event.time.end else None
            )
            task.time = f"{start:%H:%M}"
            if end is not None and end > start:
                task.time += f"–{end:%H:%M}"
        line, _, comment = command.partition("--")
        task.comment = comment.strip()
        for token in line.split()[:4]:
            if token in _TASK_MARKERS:
                task.marker = _TASK_MARKERS[token]
        tasks.append(task)
    return sorted(
        tasks,
        key=lambda task: (
            task.is_done,
            not task.is_scheduled,
            task.marker.order if task.marker else len(TaskMarker),
        ),
    )


def _tasks_html(tasks: list[Task]) -> str:
    """Return a card with today's tasks, done ones struck through."""
    if not tasks:
        return ""
    rows: list[str] = []
    for task in tasks:
        classes: str = f" {task.marker.name.lower()}" if task.marker else ""
        if task.is_done:
            classes += " done"
        title: str = (
            f' title="{escape(task.marker.description.capitalize())}"'
            if task.marker
            else ""
        )
        time: str = (
            f'<span class="muted num">{escape(task.time)}</span> '
            if task.time
            else ""
        )
        comment: str = (
            f' <span class="muted">{escape(task.comment)}</span>'
            if task.comment
            else ""
        )
        rows.append(
            f'<div class="row task{classes}"><span class="label">'
            f"<i{title}></i>{time}{task.html}{comment}</span>"
            f'<span class="today muted">{escape(task.repeat)}</span></div>'
        )
    done: int = sum(task.is_done for task in tasks)
    left: int = len(tasks) - done
    count: str = f"{left} task{'s' if left != 1 else ''}"
    if done:
        count += f" · {done} done"
    return (
        '<section class="card section tasks"'
        ' style="--cols:minmax(0, 1fr) auto">'
        "<h2>Today"
        f'<span class="score num muted">{count}</span></h2>'
        f"{''.join(rows)}</section>"
    )


def _reference_html(title: str, content: str, *, open_: bool = False) -> str:
    return (
        f'<details class="card reference"{" open" if open_ else ""}>'
        f"<summary>{escape(title)}</summary>"
        f'<div class="scroll">{content}</div></details>'
    )


def generate_dashboard_html(timeline: Timeline, settings: Settings) -> str:
    """Generate a self-contained minimalist HTML dashboard."""
    data: DashboardData = DashboardData(timeline, settings)
    sport_viewer: SportViewer = SportViewer(timeline, safe_exercises(settings))
    food_viewer: FoodViewer = FoodViewer(timeline)

    days: int = max(_HEATMAP_DAYS, _TREND_DAYS)
    rs_by_metric: dict[str, list[float | None]] = {
        metric.key: daily_r(metric, days) for metric in data.get_metrics()
    }

    tiles: list[str] = []
    sections: list[str] = []
    attention: list[tuple[float, MetricData]] = []

    for section in data.metrics.values():
        trend: list[float | None] = [
            _mean([rs_by_metric[m.key][i] for m in section.metrics])
            for i in range(days - _TREND_DAYS, days)
        ]
        score: float | None = trend[-1]
        color = r_color(score)
        tiles.append(
            f'<div class="card tile">{_ring_svg(score)}<div>'
            f'<div class="name"><i style="background:{color}"></i>'
            f"{escape(section.label)}</div>"
            f"{_trend_svg(trend, color)}</div></div>"
        )
        section_rs = {
            m.key: rs_by_metric[m.key][-_HEATMAP_DAYS:] for m in section.metrics
        }
        sections.append(_section_html(section, section_rs, score, sport_viewer))
        for metric in section.metrics:
            r = rs_by_metric[metric.key][-1]
            if r is not None and r < _ATTENTION_THRESHOLD and metric.action:
                attention.append((r, metric))

    attention_html: str = ""
    if attention:
        chips = "".join(
            f'<span class="chip"><i style="width:8px;height:8px;'
            f'border-radius:50%;background:{r_color(r)}"></i>'
            f"{escape(metric.action)}</span>"
            for r, metric in sorted(attention, key=lambda x: x[0])[
                :_MAX_ATTENTION_ITEMS
            ]
        )
        attention_html = (
            '<div class="card attention">'
            f'<span class="title">Needs attention</span>{chips}</div>'
        )

    now: datetime = datetime.fromisoformat(data.timestamp)
    tasks_html: str = _tasks_html(today_tasks(timeline, now.date()))
    medications_html: str = _medications_html(
        current_medications(timeline), now
    )
    weight_html: str = _weight_html(WeightData(timeline, settings, now), now)
    year_start, today = _year_so_far(now)
    places_html: str = _places_html(
        count_days_by_place(timeline, year_start, today), year_start, today
    )
    languages_html: str = _languages_html(language_data(timeline))
    css: str = DASHBOARD_CSS_PATH.read_text(encoding="utf-8")
    script: str = DASHBOARD_JS_PATH.read_text(encoding="utf-8")
    references: str = (
        _reference_html(
            "Exercises by muscle group",
            sport_viewer.get_html_exercises_by_subgroup(),
        )
        + _reference_html("Exercises", sport_viewer.get_html_exercises())
        + _reference_html("Food", food_viewer.get_html_food())
    )

    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>Dashboard</title>\n"
        f"<style>\n{css}</style>\n</head>\n<body>\n<main>\n"
        f'<div class="sections">{"".join(sections)}</div>\n'
        f'<div class="sections">{tasks_html}{weight_html}'
        f"{_bookshelf_html(data.finished_books)}"
        f"{medications_html}{places_html}</div>\n"
        f"{languages_html}\n"
        f"{attention_html}\n"
        f'<div class="overview">{"".join(tiles)}</div>\n'
        f"{references}\n"
        f"</main>\n<script>\n{script}</script>\n</body>\n</html>"
    )
    # Temporary removed:
    #   - `_books_html(data.finished_books_this_year)`.


_STATUS_WORDS: list[tuple[float, str]] = [(1.0, "bad"), (2.0, "warning")]


def _plain_number(value: float | None) -> str:
    """Format a number for plain text: no thousands separators or exponents."""
    if value is None:
        return ""
    if abs(value) >= 100:  # noqa: PLR2004
        return f"{value:.0f}"
    if abs(value) < 0.001:  # noqa: PLR2004
        return "0"
    return f"{value:.3g}"


def _plain_score(r: float | None) -> str:
    return "" if r is None else f"{r:.2f}"


def _status(r: float | None) -> str:
    if r is None:
        return "no data"
    for limit, word in _STATUS_WORDS:
        if r < limit:
            return word
    return "good"


def _days_since_nonzero(metric: MetricData) -> str:
    all_values: list[float] = [*metric.values, metric.today]
    for days_ago, value in enumerate(reversed(all_values)):
        if value > 0:
            return "today" if days_ago == 0 else f"{days_ago} d ago"
    return "never"


def _markdown_table(header: list[str], rows: list[list[str]]) -> str:
    lines = [
        "| " + " | ".join(header) + " |",
        "|" + "|".join("---" for _ in header) + "|",
    ]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def generate_dashboard_markdown(timeline: Timeline, settings: Settings) -> str:
    """Generate the dashboard as Markdown for reading by LLMs."""
    data: DashboardData = DashboardData(timeline, settings)
    sport_viewer: SportViewer = SportViewer(timeline, safe_exercises(settings))

    now: datetime = datetime.fromisoformat(data.timestamp)
    day: datetime = now - timedelta(hours=DAY_THRESHOLD)
    days: int = 31
    rs_by_metric: dict[str, list[float | None]] = {
        metric.key: daily_r(metric, days) for metric in data.get_metrics()
    }

    lines: list[str] = [
        f"# Personal dashboard, {day:%Y-%m-%d}",
        "",
        f"Generated {now:%Y-%m-%d %H:%M}. A day starts at"
        f" {DAY_THRESHOLD:02d}:00, so today's values may be incomplete.",
        "",
        "## How to read",
        "",
        "- **Today**: value logged so far today.",
        "- **Average**: exponential moving average of daily values. **Window**"
        " is the number of days it effectively covers, 1 / (1 − α).",
        "- **Hard min / soft min / goal / soft max / hard max**: thresholds."
        " Empty means not set.",
        "- **Score** (0–3) compares the average with the thresholds: below 1"
        " is outside the hard limits (bad), 1–2 is between hard and soft"
        " limits (warning), 2–3 is within the soft limits (good), 3 is at the"
        " goal or better.",
        "- **7 d ago / 30 d ago**: the score back then, to show the trend.",
        "- **Last**: when the value was last nonzero.",
        "- Unit `days`: daily value is the number of times it was done that"
        " day, so the average is how often it is done (0.5 = every second"
        " day).",
        "",
    ]
    profile = [
        f"{key}: {settings.get(key)}"
        for key in ("sex", "age", "height")
        if settings.get(key) is not None
    ]
    if profile:
        lines += [f"Profile: {', '.join(profile)} (height in cm).", ""]

    lines += ["## Sections", ""]
    section_rows: list[list[str]] = []
    attention: list[tuple[float, MetricData]] = []
    for section in data.metrics.values():
        score, week, month = (
            _mean([rs_by_metric[m.key][i] for m in section.metrics])
            for i in (-1, -8, -31)
        )
        section_rows.append(
            [
                section.label,
                _plain_score(score),
                _status(score),
                _plain_score(week),
                _plain_score(month),
            ]
        )
        for metric in section.metrics:
            r = rs_by_metric[metric.key][-1]
            if r is not None and r < _ATTENTION_THRESHOLD and metric.action:
                attention.append((r, metric))
    lines += [
        _markdown_table(
            ["Section", "Score", "Status", "7 d ago", "30 d ago"], section_rows
        ),
        "",
    ]

    if attention:
        lines += ["## Needs attention (score below 1)", ""]
        lines += [
            f"- {metric.action} ({metric.label}, score {r:.2f})"
            for r, metric in sorted(attention, key=lambda x: x[0])
        ]
        lines.append("")

    header = [
        "Metric",
        "Action",
        "Unit",
        "Today",
        "Average",
        "Window",
        "Hard min",
        "Soft min",
        "Goal",
        "Soft max",
        "Hard max",
        "Score",
        "Status",
        "7 d ago",
        "30 d ago",
        "Last",
    ]
    for section in data.metrics.values():
        rows: list[list[str]] = []

        def current(metric: MetricData) -> float:
            value = rs_by_metric[metric.key][-1]
            return value if value is not None else _MAX_R

        for metric in sorted(section.metrics, key=current):
            rs = rs_by_metric[metric.key]
            thresholds = _today_thresholds(metric)
            average = make_ema([*metric.values, metric.today], metric.alpha)[-1]
            window = round(1 / (1 - metric.alpha)) if metric.alpha < 1 else ""
            rows.append(
                [
                    metric.label,
                    metric.action or "",
                    metric.unit,
                    _plain_number(metric.today),
                    _plain_number(average),
                    str(window),
                    _plain_number(thresholds.hard_min),
                    _plain_number(thresholds.soft_min),
                    _plain_number(thresholds.goal),
                    _plain_number(thresholds.soft_max),
                    _plain_number(thresholds.hard_max),
                    _plain_score(rs[-1]),
                    _status(rs[-1]),
                    _plain_score(rs[-8]),
                    _plain_score(rs[-31]),
                    _days_since_nonzero(metric),
                ]
            )
        lines += [f"## {section.label}", "", _markdown_table(header, rows), ""]

    year_start, today = _year_so_far(now)
    place_days = count_days_by_place(timeline, year_start, today)
    if place_days:
        lines += [
            f"## Places in {year_start.year}",
            "",
            f"Days spent in each country and city from {year_start} to {today}"
            f" ({(today - year_start).days + 1} days). A day is counted for"
            " every place visited on that day, so travel days are counted for"
            " both places.",
            "",
            _markdown_table(
                ["Country", "City", "Days"],
                [
                    row
                    for country in place_days
                    for row in [
                        [country.country, "(all)", str(len(country.dates))],
                        *(
                            [country.country, city, str(len(dates))]
                            for city, dates in sorted(
                                country.cities.items(),
                                key=lambda x: (-len(x[1]), x[0]),
                            )
                        ),
                    ]
                ],
            ),
            "",
        ]

    languages_data = language_data(timeline)
    if shown := _shown_languages(languages_data):
        lines += [
            "## Languages",
            "",
            "All-time hours spent on languages other than native, by method"
            f" (languages with less than {_LANGUAGE_MIN_HOURS:g} h are"
            " omitted).",
            "",
            _markdown_table(
                ["Language", "Total", *(method.name for method in methods)],
                [
                    [
                        language.to_string(),
                        _format_hours(languages_data.totals[language]),
                        *(
                            _format_hours(
                                sum(
                                    languages_data.data[language][
                                        method
                                    ].values()
                                )
                            )
                            for method in methods
                        ),
                    ]
                    for language in shown
                ],
            ),
            "",
        ]

    weight = WeightData(timeline, settings, now)
    if weight.points:
        latest_time, latest = weight.points[-1]
        month_ago = [
            value
            for moment, value in weight.long
            if moment <= latest_time - timedelta(days=30)
        ]
        short, long = _WEIGHT_WINDOWS
        weight_rows: list[list[str]] = [
            ["Latest measurement", f"{latest:.1f} kg ({latest_time:%Y-%m-%d})"],
            [f"{short}-day average", f"{weight.short[-1][1]:.1f} kg"],
            [f"{long}-day average", f"{weight.long[-1][1]:.1f} kg"],
        ]
        if month_ago:
            weight_rows.append(
                [f"{long}-day average 30 days ago", f"{month_ago[-1]:.1f} kg"]
            )
        if (bmi := weight.bmi()) is not None:
            weight_rows.append(["BMI", f"{bmi:.1f}"])
        if weight.underweight is not None:
            weight_rows.append(
                [
                    f"Underweight limit (BMI {UNDERWEIGHT_BMI})",
                    f"{weight.underweight:.1f} kg",
                ]
            )
        lines += [
            "## Weight",
            "",
            _markdown_table(["Measure", "Value"], weight_rows),
            "",
        ]

    if tasks := today_tasks(timeline, now.date()):
        lines += ["## Tasks for today", ""]
        for task in tasks:
            details: list[str] = [
                detail
                for detail in (
                    task.time,
                    task.repeat,
                    task.comment,
                )
                if detail
            ]
            lines.append(
                f"- [{'x' if task.is_done else ' '}] {task.to_text()}"
                + (f" ({task.marker.description})" if task.marker else "")
                + (f" — {'; '.join(details)}" if details else "")
            )
        lines.append("")

    medications = current_medications(timeline)
    if medications:
        lines += [
            "## Medications",
            "",
            "Medications in use, soonest expiration first.",
            "",
            _markdown_table(
                ["Medication", "Expires", "Status", "Storage temperature"],
                [
                    [
                        medication.title or medication.id or "",
                        _expiration_date(medication),
                        _expires_in((upper - now).total_seconds() / 86400),
                        medication.temperature or "",
                    ]
                    for medication, upper in medications
                ],
            ),
            "",
        ]

    if books := data.finished_books_this_year:
        year = books[-1][0].year
        lines += [f"## Books finished in {year}", ""]
        has_authors: bool = any(book.author for _, book in books)
        lines.append(
            _markdown_table(
                [
                    "Finished",
                    "Title",
                    *(["Author"] if has_authors else []),
                    "Pages",
                ],
                [
                    [
                        f"{finished:%Y-%m-%d}",
                        book.title or book.id or "",
                        *([book.author or ""] if has_authors else []),
                        _book_pages(book),
                    ]
                    for finished, book in books
                ],
            )
        )
        lines.append("")

    groups: list[str] = [
        metric.key.removeprefix("muscle_").removesuffix("_day")
        for metric in data.get_metrics()
        if metric.key.startswith("muscle_") and metric.key.endswith("_day")
    ]
    if groups and sport_viewer.places:
        lines += [
            "## Exercises by muscle group",
            "",
            "Exercises available at each place, with the share of the"
            " exercise that works the group.",
            "",
        ]
        places = sport_viewer.places
        exercise_rows: list[list[str]] = []
        for group in groups:
            cells = [group]
            for place in places:
                names = sport_viewer.by_group[group][place.id]
                cells.append(
                    ", ".join(
                        f"{name} ({ratio:.1f})"
                        for name, ratio in sorted(
                            names.items(), key=lambda x: -x[1]
                        )
                    )
                )
            exercise_rows.append(cells)
        lines += [
            _markdown_table(
                ["Muscle group", *(p.id for p in places)],
                exercise_rows,
            ),
            "",
        ]

    return "\n".join(lines)
