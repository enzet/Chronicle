"""Events related to sports and physical activity."""

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, ClassVar, override

from chronicle.argument import Argument, Arguments
from chronicle.event.core import Event
from chronicle.summary.core import Summary
from chronicle.time import Timedelta
from chronicle.value import (
    Distance,
    Durations,
    Integers,
    Kilocalories,
    Pace,
    Speed,
    Weights,
)

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

logger: logging.Logger = logging.getLogger(__name__)


@dataclass
class SportEvent(Event):
    """Excercise, warmup or any other sport activity."""

    energy: float | None = None
    """Spent energy in kilocalories."""

    muscle_groups: ClassVar[dict[str, float]] = {}
    """Muscle groups trained by this activity, mapped to their relative
    contribution as a fraction (values should sum to 1.0).
    """

    equipment: ClassVar[frozenset[str]] = frozenset()
    """Equipment required to perform this activity."""

    arguments: ClassVar[Arguments] = Arguments(
        ["sport"], "sport"
    ).add_class_argument("energy", Kilocalories)

    def get_color(self) -> str:
        return "#008800"

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        if self.energy is not None:
            summary.register_energy_expenditure(self.energy * ratio)


@dataclass
class MoveEvent(SportEvent):
    """Event representing a moving activity."""

    duration: Timedelta | None = None
    """Moving time."""

    distance: float | None = None
    """Distance in meters."""

    pace: Timedelta | None = None
    """Pace in seconds per kilometer."""

    speed: float | None = None
    """Speed in km/h."""

    kilocalories: float | None = None
    """Kilocalories burned."""

    arguments: ClassVar[Arguments] = (
        Arguments(["move"], "move")
        .add_class_argument("duration", Timedelta)
        .add_class_argument("distance", Distance)
        .add_class_argument("speed", Speed)
        .add_class_argument("pace", Pace)
        .add_class_argument("kilocalories", Kilocalories)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        super().register_summary(summary, ratio, is_main=is_main)
        if self.distance is not None:
            summary.register_move_distance(self.distance * ratio)
        if self.kilocalories is not None:
            summary.register_move_energy(self.kilocalories * ratio)


@dataclass
class RunEvent(MoveEvent):
    """Event representing running."""

    arguments: ClassVar[Arguments] = MoveEvent.arguments.replace(["run"], "run")

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        super().register_summary(summary, ratio, is_main=is_main)
        if self.distance is not None:
            summary.register_cardio_distance(self.distance * ratio)


@dataclass
class HikeEvent(MoveEvent):
    """Event representing hiking."""

    arguments: ClassVar[Arguments] = MoveEvent.arguments.replace(
        ["hike"], "hike"
    )


@dataclass
class LongboardEvent(MoveEvent):
    """Event representing longboarding."""

    arguments: ClassVar[Arguments] = MoveEvent.arguments.replace(
        ["longboard"], "longboard"
    )


@dataclass
class WalkEvent(MoveEvent):
    """Event representing walking."""

    arguments: ClassVar[Arguments] = MoveEvent.arguments.replace(
        ["walk"], "walk"
    )


@dataclass
class SwimEvent(MoveEvent):
    """Event representing swimming.

    E.g. `swim 30:00` or `swim 1000m 25:00`.
    """

    arguments: ClassVar[Arguments] = MoveEvent.arguments.replace(
        ["swim"], "swim"
    )


@dataclass
class WarmUpEvent(SportEvent):
    """Event representing warming up."""

    arguments: ClassVar[Arguments] = SportEvent.arguments.replace(
        ["warm_up"], "warm_up"
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        super().register_summary(summary, ratio, is_main=is_main)
        if is_main:
            summary.register_sport_session()


@dataclass
class StretchEvent(SportEvent):
    """Event representing stretching."""

    description: str | None = None
    """Name of the stretching exercise."""

    sets: list[int] | None = None
    """The number of repetitions of each set."""

    arguments: ClassVar[Arguments] = (
        SportEvent.arguments.replace(["stretch"], "stretch")
        .add(Argument("description"), is_main=True)
        .add_class_argument("sets", Integers)
    )


@dataclass
class CyclingEvent(SportEvent):
    """Event representing cycling."""

    arguments: ClassVar[Arguments] = SportEvent.arguments.replace(
        ["cycling"], "cycling"
    )


@dataclass
class PingPongEvent(SportEvent):
    """Event representing playing ping-pong (table tennis)."""

    arguments: ClassVar[Arguments] = SportEvent.arguments.replace(
        ["ping_pong"], "ping_pong"
    )


@dataclass
class WorkoutEvent(SportEvent):
    """Event representing a general workout without specified exercises.

    E.g. `workout 16:15 57kcal`.
    """

    duration: Timedelta | None = None
    """Workout time."""

    arguments: ClassVar[Arguments] = SportEvent.arguments.replace(
        ["workout"], "workout"
    ).add_class_argument("duration", Timedelta)

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        super().register_summary(summary, ratio, is_main=is_main)
        if is_main:
            summary.register_sport_session()


@dataclass
class KickScooterEvent(SportEvent):
    """Event representing using a kick scooter."""

    service: str | None = None
    """Service used to rent the kick scooter."""

    arguments: ClassVar[Arguments] = Arguments(
        ["kick_scooter"], "kick_scooter"
    ).add(Argument("service", prefix="using"))


@dataclass
class ExerciseEvent(SportEvent):
    """Event representing a countable sport activity."""

    sets: list[int] | None = None
    """The number of repetitions of each set."""

    weights: list[float] | None = None
    """The weights used for each set."""

    min_sets_to_count: ClassVar[int] = 3
    """Minimum total repetitions for the event to count as an exercise."""

    bodyweight_fraction: ClassVar[float | None] = None
    """Fraction of body weight used as load (e.g. 0.69 for push-ups).

    When set, body weight from the summary is used as the base load per rep,
    with any recorded `weights` added on top (e.g. weighted chin-ups).
    If body weight is unknown, tonnage is skipped for this exercise.
    """

    limbs: ClassVar[int] = 1
    """Number of limbs holding the weight simultaneously.

    For bilateral exercises (e.g. dumbbell lateral raises with one dumbbell
    per hand), set to 2 so that the per-dumbbell weight entered by the user
    is multiplied by 2 when computing tonnage.
    """

    kcal_per_kg_rep: ClassVar[float | None] = None
    """Estimated kilocalories burned per kg·rep of tonnage.

    Derived from: ROM_m × g / (gross_efficiency × J_per_kcal)
    × eccentric_factor, using 2.5% gross efficiency and 1.3× eccentric
    multiplier. Gross efficiency (~2.5%) accounts for cardiovascular,
    respiratory, and stabiliser overhead beyond pure muscle contraction.
    Used to estimate energy when no explicit value is recorded.
    """

    kcal_per_rep: ClassVar[float | None] = None
    """Fallback energy cost per repetition for exercises where tonnage-based
    estimation does not apply (rotational movements, bodyweight-only
    cardio, negligible ROM).
    """

    arguments: ClassVar[Arguments] = (
        SportEvent.arguments.replace(["exercise"], "exercise")
        .add_class_argument("sets", Integers)
        .add_class_argument("weights", Weights)
    )

    def __post_init__(self) -> None:
        if self.sets is not None and self.weights is not None:
            if len(self.weights) == 1 and len(self.sets) > 1:
                self.weights = self.weights * len(self.sets)
            elif len(self.weights) != len(self.sets):
                logger.warning(
                    "Sets length %d doesn't match weights length %d for %s.",
                    len(self.sets),
                    len(self.weights),
                    self,
                )

    def __init_subclass__(
        cls,
        command: str | None = None,
        muscle_groups: dict[str, float] | None = None,
        equipment: set[str] | frozenset[str] | None = None,
        kcal_per_kg_rep: float | None = None,
        kcal_per_rep: float | None = None,
        limbs: int = 1,
        **kwargs: Any,
    ) -> None:
        super().__init_subclass__(**kwargs)
        if command is not None:
            cls.arguments = ExerciseEvent.arguments.replace([command], command)
        if muscle_groups is not None:
            cls.muscle_groups = dict(muscle_groups)
        if equipment is not None:
            cls.equipment = frozenset(equipment)
        if kcal_per_kg_rep is not None:
            cls.kcal_per_kg_rep = kcal_per_kg_rep
        if kcal_per_rep is not None:
            cls.kcal_per_rep = kcal_per_rep
        cls.limbs = limbs

    def _compute_tonnage(self, body_weight_kg: float | None) -> float | None:
        """Return total tonnage in kg·reps, or None if not computable."""
        if self.sets is None:
            return None
        if self.weights is not None:
            base = [w * self.limbs for w in self.weights]
            if self.bodyweight_fraction is not None and body_weight_kg:
                bw_load = self.bodyweight_fraction * body_weight_kg
                base = [w + bw_load for w in base]
            return sum(r * w for r, w in zip(self.sets, base, strict=True))
        if self.bodyweight_fraction is not None and body_weight_kg is not None:
            return sum(self.sets) * (self.bodyweight_fraction * body_weight_kg)
        return None

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        super().register_summary(summary, ratio, is_main=is_main)
        if self.sets is not None:
            summary.exercises[self.arguments.command] += sum(self.sets) * ratio

        if (
            self.sets is not None
            and is_main
            and len(self.sets) >= self.min_sets_to_count
        ):
            summary.register_sport_session()
            for group, group_ratio in self.muscle_groups.items():
                summary.muscle_groups[group] += group_ratio

        tonnage = self._compute_tonnage(summary.body_weight_kg)
        if tonnage is not None:
            summary.register_strength_tonnage(tonnage * ratio)

        energy_expenditure = None
        if self.energy is not None:
            energy_expenditure = self.energy
        elif self.sets is not None:
            if tonnage is not None and self.kcal_per_kg_rep is not None:
                energy_expenditure = tonnage * self.kcal_per_kg_rep * ratio
            elif self.kcal_per_rep is not None:
                energy_expenditure = sum(self.sets) * self.kcal_per_rep * ratio

        if energy_expenditure is not None:
            summary.register_energy_expenditure(energy_expenditure)
        else:
            logger.debug("No energy expenditure for `%s`.", self)


@dataclass
class TimeExerciseEvent(SportEvent):
    """Event representing a sport activity measured by hold time.

    E.g. plank: `plank 0:45,0:50,1:00` or `plank 3x1:00`.
    """

    sets: list[timedelta] | None = None
    """Duration of each set."""

    min_sets_to_count: ClassVar[int] = 3
    """Minimum number of sets for the event to count as an exercise."""

    kcal_per_second: ClassVar[float | None] = None
    """Estimated kilocalories burned per second of the exercise."""

    arguments: ClassVar[Arguments] = SportEvent.arguments.replace(
        ["time_exercise"], "time_exercise"
    ).add_class_argument("sets", Durations, printer=Durations.format)

    def __init_subclass__(
        cls,
        command: str | None = None,
        muscle_groups: dict[str, float] | None = None,
        equipment: set[str] | frozenset[str] | None = None,
        kcal_per_second: float | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init_subclass__(**kwargs)
        if command is not None:
            cls.arguments = TimeExerciseEvent.arguments.replace(
                [command], command
            )
        if muscle_groups is not None:
            cls.muscle_groups = dict(muscle_groups)
        if equipment is not None:
            cls.equipment = frozenset(equipment)
        if kcal_per_second is not None:
            cls.kcal_per_second = kcal_per_second

    def get_total_seconds(self) -> float:
        """Get total duration of all sets in seconds."""
        if self.sets is None:
            return 0.0
        return sum(x.total_seconds() for x in self.sets)

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        super().register_summary(summary, ratio, is_main=is_main)
        if self.sets is None:
            return

        total_seconds: float = self.get_total_seconds()
        summary.exercises[self.arguments.command] += total_seconds * ratio

        if is_main and len(self.sets) >= self.min_sets_to_count:
            summary.register_sport_session()
            for group, group_ratio in self.muscle_groups.items():
                summary.muscle_groups[group] += group_ratio

        if self.energy is None and self.kcal_per_second is not None:
            summary.register_energy_expenditure(
                total_seconds * self.kcal_per_second * ratio
            )


@dataclass
class HeavyLabourEvent(SportEvent):
    """Event representing heavy manual labour (counts as exercise)."""

    duration: Timedelta | None = None
    """Duration of the labour activity."""

    arguments: ClassVar[Arguments] = SportEvent.arguments.replace(
        ["heavy_labour"], "heavy_labour"
    ).add_class_argument("duration", Timedelta)

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        super().register_summary(summary, ratio, is_main=is_main)
        if is_main:
            summary.register_sport_session()
            for group, group_ratio in self.muscle_groups.items():
                summary.muscle_groups[group] += group_ratio


@dataclass
class StumpRemovalEvent(HeavyLabourEvent):
    """Event representing tree stump removal or heavy digging."""

    muscle_groups: ClassVar[dict[str, float]] = {
        "back/horizontal": 0.25,
        "legs/quads": 0.2,
        "arms/biceps": 0.15,
        "core/extension": 0.15,
        "arms/triceps": 0.1,
        "core/stabilizers": 0.1,
        "shoulders/side": 0.05,
    }

    arguments: ClassVar[Arguments] = HeavyLabourEvent.arguments.replace(
        ["stump_removal"], "stump_removal"
    )


@dataclass
class PlankEvent(
    TimeExerciseEvent,
    command="plank",
    muscle_groups={
        "core/abs": 0.4,
        "core/stabilizers": 0.3,
        "shoulders/front": 0.2,
        "arms/forearms": 0.1,
    },
    kcal_per_second=0.07,
):
    """Event representing planking."""


@dataclass
class SidePlankEvent(
    TimeExerciseEvent,
    command="side_plank",
    muscle_groups={
        "core/obliques": 0.45,
        "core/stabilizers": 0.25,
        "legs/glutes": 0.15,
        "shoulders/side": 0.1,
        "core/abs": 0.05,
    },
    kcal_per_second=0.05,
):
    """Event representing side plank."""


@dataclass
class HighPlankEvent(
    TimeExerciseEvent,
    command="high_plank",
    muscle_groups={
        "core/abs": 0.35,
        "core/stabilizers": 0.25,
        "chest/mid": 0.15,
        "arms/triceps": 0.15,
        "shoulders/front": 0.1,
    },
    kcal_per_second=0.07,
):
    """Event representing high plank."""


@dataclass
class BoxingEvent(
    TimeExerciseEvent,
    command="boxing",
    muscle_groups={
        "shoulders/front": 0.25,
        "core/obliques": 0.2,
        "arms/triceps": 0.15,
        "chest/mid": 0.1,
        "back/horizontal": 0.1,
        "legs/quads": 0.1,
        "calves": 0.1,
    },
    equipment={"punching_bag"},
    kcal_per_second=0.15,
):
    """Event representing boxing rounds, e.g. `boxing 3x3:00`."""


@dataclass
class HighKneeEvent(
    ExerciseEvent,
    command="high_knee",
    muscle_groups={
        "legs/quads": 0.35,
        "core/abs": 0.25,
        "legs/glutes": 0.2,
        "calves": 0.2,
    },
    kcal_per_rep=0.1,
):
    """Event representing high knees."""


@dataclass
class SquatsEvent(
    ExerciseEvent,
    command="squats",
    muscle_groups={
        "legs/quads": 0.4,
        "legs/glutes": 0.4,
        "legs/adductors": 0.2,
    },
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m
):
    """Event representing squats."""

    bodyweight_fraction: ClassVar[float | None] = 0.75


@dataclass
class BulgarianSplitSquatsEvent(
    ExerciseEvent,
    command="bulgarian_split_squats",
    muscle_groups={
        "legs/quads": 0.45,
        "legs/glutes": 0.4,
        "legs/adductors": 0.15,
    },
    equipment={"bench"},
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m
):
    """Event representing Bulgarian split squats (rear foot elevated).

    Repetitions are counted per leg.
    """

    bodyweight_fraction: ClassVar[float | None] = 0.75


@dataclass
class ChinUpsEvent(
    ExerciseEvent,
    command="chin_ups",
    muscle_groups={"back/vertical": 0.5, "arms/biceps": 0.5},
    equipment={"pull_up_bar"},
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m
):
    """Event representing chin ups."""

    bodyweight_fraction: ClassVar[float | None] = 0.75


@dataclass
class SitUpsEvent(
    ExerciseEvent,
    command="sit_ups",
    muscle_groups={"core/abs": 1.0},
    kcal_per_kg_rep=0.043,  # ROM ~0.35 m
):
    """Event representing sit ups."""

    bodyweight_fraction: ClassVar[float | None] = 0.44


@dataclass
class SquatJumpsEvent(
    ExerciseEvent,
    command="squat_jumps",
    muscle_groups={"legs/quads": 0.7, "legs/glutes": 0.3},
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m
):
    """Event representing squat jumps."""

    bodyweight_fraction: ClassVar[float | None] = 1.0


@dataclass
class DipsEvent(
    ExerciseEvent,
    command="dips",
    muscle_groups={"arms/triceps": 0.6, "chest/mid": 0.4},
    equipment={"dip_bars"},
    kcal_per_kg_rep=0.049,  # ROM ~0.4 m
):
    """Event representing dips."""

    bodyweight_fraction: ClassVar[float | None] = 0.75


@dataclass
class PushUpsEvent(
    ExerciseEvent,
    command="push_ups",
    muscle_groups={
        "chest/mid": 0.7,
        "arms/triceps": 0.2,
        "shoulders/front": 0.1,
    },
    kcal_per_kg_rep=0.043,  # ROM ~0.35 m
):
    """Event representing push ups."""

    bodyweight_fraction: ClassVar[float | None] = 0.69


@dataclass
class DeclinePushUpsEvent(
    ExerciseEvent,
    command="decline_push_ups",
    muscle_groups={
        "chest/upper": 0.65,
        "arms/triceps": 0.25,
        "shoulders/front": 0.1,
    },
    kcal_per_kg_rep=0.043,  # ROM ~0.35 m
):
    """Event representing decline push ups (feet elevated)."""

    bodyweight_fraction: ClassVar[float | None] = 0.75


@dataclass
class JumpingJacksEvent(
    ExerciseEvent,
    command="jumping_jacks",
    muscle_groups={"legs/quads": 0.5, "legs/glutes": 0.5},
    kcal_per_rep=0.1,
):
    """Event representing jumping jacks."""


@dataclass
class HandGripsEvent(
    ExerciseEvent,
    command="hand_grips",
    muscle_groups={"arms/forearms": 1.0},
    equipment={"hand_gripper"},
    kcal_per_rep=0.01,
):
    """Event representing hand grips."""


@dataclass
class BurpeeEvent(
    ExerciseEvent,
    command="burpee",
    muscle_groups={
        "legs/quads": 0.35,
        "core/stabilizers": 0.3,
        "chest/mid": 0.2,
        "arms/triceps": 0.15,
    },
    kcal_per_rep=0.5,
):
    """Event representing burpees."""


@dataclass
class RussianTwistsEvent(
    ExerciseEvent,
    command="russian_twists",
    muscle_groups={"core/obliques": 1.0},
    kcal_per_rep=0.05,
):
    """Event representing russian twists."""


@dataclass
class PecDeckEvent(
    ExerciseEvent,
    command="pec_deck",
    muscle_groups={"chest/mid": 1.0},
    equipment={"pec_deck_machine"},
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m arc
):
    """Event representing pec deck machine exercise."""


@dataclass
class LegExtensionEvent(
    ExerciseEvent,
    command="leg_extension",
    muscle_groups={"legs/quads": 1.0},
    equipment={"leg_extension_machine"},
    kcal_per_kg_rep=0.055,  # ROM ~0.45 m
):
    """Event representing leg extension machine exercise."""


@dataclass
class BarbellCurlEvent(
    ExerciseEvent,
    command="barbell_curl",
    muscle_groups={"arms/biceps": 1.0},
    equipment={"barbell"},
    kcal_per_kg_rep=0.043,  # ROM ~0.35 m
):
    """Event representing barbell curl."""


@dataclass
class BarbellBenchPressEvent(
    ExerciseEvent,
    command="barbell_bench_press",
    muscle_groups={"chest/mid": 0.7, "arms/triceps": 0.3},
    equipment={"barbell", "bench"},
    kcal_per_kg_rep=0.055,  # ROM ~0.45 m
):
    """Event representing barbell bench press."""


@dataclass
class ChestPressEvent(
    ExerciseEvent,
    command="chest_press",
    muscle_groups={
        "chest/mid": 0.65,
        "arms/triceps": 0.25,
        "shoulders/front": 0.1,
    },
    equipment={"chest_press_machine"},
    kcal_per_kg_rep=0.049,  # ROM ~0.4 m
):
    """Event representing chest press machine exercise."""


@dataclass
class DeclineSitUpsEvent(
    ExerciseEvent,
    command="decline_sit_ups",
    muscle_groups={"core/abs": 1.0},
    equipment={"decline_bench"},
    kcal_per_kg_rep=0.043,  # ROM ~0.35 m
):
    """Event representing decline sit ups."""


@dataclass
class DumbbellLateralRaiseEvent(
    ExerciseEvent,
    command="dumbbell_lateral_raise",
    muscle_groups={"shoulders/side": 1.0},
    equipment={"dumbbell"},
    limbs=2,
    kcal_per_kg_rep=0.084,  # ROM ~0.55 m arc, 20% efficiency (isolation)
):
    """Event representing dumbbell lateral raises."""

    bodyweight_fraction: ClassVar[float | None] = 0.05


@dataclass
class SupermanEvent(
    ExerciseEvent,
    command="superman",
    muscle_groups={
        "core/extension": 0.5,
        "legs/glutes": 0.3,
        "back/horizontal": 0.2,
    },
    kcal_per_rep=0.04,
):
    """Event representing superman exercise."""


@dataclass
class SeatedLegCurlEvent(
    ExerciseEvent,
    command="seated_leg_curl",
    muscle_groups={"legs/hamstrings": 1.0},
    equipment={"seated_leg_curl_machine"},
    kcal_per_kg_rep=0.055,  # ROM ~0.45 m
):
    """Event representing seated leg curl machine exercise."""


@dataclass
class LatPulldownsEvent(
    ExerciseEvent,
    command="lat_pulldowns",
    muscle_groups={"back/vertical": 0.7, "arms/biceps": 0.3},
    equipment={"lat_machine"},
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m
):
    """Event representing lat pulldown exercise."""


@dataclass
class CrunchesEvent(
    ExerciseEvent,
    command="crunches",
    muscle_groups={"core/abs": 1.0},
    kcal_per_kg_rep=0.024,  # ROM ~0.2 m
):
    """Event representing crunches."""

    bodyweight_fraction: ClassVar[float | None] = 0.35


@dataclass
class StandingCalfRaisesEvent(
    ExerciseEvent,
    command="standing_calf_raises",
    muscle_groups={"calves": 1.0},
    kcal_per_kg_rep=0.018,  # ROM ~0.15 m
):
    """Event representing standing calf raises."""


@dataclass
class RomanChairEvent(
    ExerciseEvent,
    command="roman_chair",
    muscle_groups={
        "core/extension": 0.5,
        "legs/glutes": 0.3,
        "legs/hamstrings": 0.2,
    },
    equipment={"roman_chair"},
    kcal_per_kg_rep=0.049,  # ROM ~0.4 m
):
    """Event representing roman chair exercise."""


@dataclass
class RearDeltPecFlyEvent(
    ExerciseEvent,
    command="rear_delt_pec_fly",
    muscle_groups={"shoulders/rear": 0.65, "back/horizontal": 0.35},
    equipment={"rear_delt_pec_fly_machine"},
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m arc
):
    """Event representing rear delt pec fly exercise."""


@dataclass
class DumbbellCurlEvent(
    ExerciseEvent,
    command="dumbbell_curl",
    muscle_groups={"arms/biceps": 1.0},
    equipment={"dumbbell"},
    kcal_per_kg_rep=0.043,  # ROM ~0.35 m
):
    """Event representing dumbbell curl."""


@dataclass
class BicepsCurlMachineEvent(
    ExerciseEvent,
    command="biceps_curl_machine",
    muscle_groups={"arms/biceps": 1.0},
    equipment={"biceps_curl_machine"},
    kcal_per_kg_rep=0.043,  # ROM ~0.35 m
):
    """Event representing biceps curl on a machine."""


@dataclass
class LegPressEvent(
    ExerciseEvent,
    command="leg_press",
    muscle_groups={"legs/quads": 0.6, "legs/glutes": 0.4},
    equipment={"leg_press_machine"},
    kcal_per_kg_rep=0.049,  # ROM ~0.4 m
):
    """Event representing leg press machine exercise."""


@dataclass
class SeatedLegPressEvent(
    ExerciseEvent,
    command="seated_leg_press",
    muscle_groups={"legs/quads": 0.6, "legs/glutes": 0.4},
    equipment={"seated_leg_press_machine"},
    kcal_per_kg_rep=0.049,  # ROM ~0.4 m
):
    """Event representing seated leg press machine exercise."""


@dataclass
class ProneLegCurlEvent(
    ExerciseEvent,
    command="prone_leg_curl",
    muscle_groups={"legs/hamstrings": 1.0},
    equipment={"prone_leg_curl_machine"},
    kcal_per_kg_rep=0.055,  # ROM ~0.45 m
):
    """Event representing prone leg curl machine exercise."""


@dataclass
class SteeringWheelEvent(
    ExerciseEvent,
    command="steering_wheel",
    muscle_groups={"core/obliques": 0.7, "shoulders/side": 0.3},
    equipment={"plate"},
    kcal_per_rep=0.05,
):
    """Event representing steering wheel exercise."""


@dataclass
class DumbbellOverheadTricepExtensionEvent(
    ExerciseEvent,
    command="dumbbell_overhead_tricep_extension",
    muscle_groups={"arms/triceps": 1.0},
    equipment={"dumbbell"},
    kcal_per_kg_rep=0.043,  # ROM ~0.35 m
):
    """Event representing dumbbell overhead tricep extension."""


@dataclass
class DeadBugEvent(
    ExerciseEvent,
    command="dead_bug",
    muscle_groups={
        "core/abs": 0.5,
        "core/stabilizers": 0.35,
        "core/obliques": 0.15,
    },
    kcal_per_rep=0.04,
):
    """Event representing dead bug exercise."""


@dataclass
class BirdDogEvent(
    ExerciseEvent,
    command="bird_dog",
    muscle_groups={
        "core/stabilizers": 0.35,
        "core/extension": 0.3,
        "legs/glutes": 0.2,
        "core/obliques": 0.15,
    },
    kcal_per_rep=0.04,
):
    """Event representing bird dog exercise."""


@dataclass
class DumbbellOverheadPressEvent(
    ExerciseEvent,
    command="dumbbell_overhead_press",
    muscle_groups={
        "shoulders/front": 0.45,
        "shoulders/side": 0.25,
        "arms/triceps": 0.3,
    },
    equipment={"dumbbell"},
    kcal_per_kg_rep=0.049,  # ROM ~0.4 m
):
    """Event representing dumbbell overhead press exercise."""


@dataclass
class LowRowEvent(
    ExerciseEvent,
    command="low_row",
    muscle_groups={
        "back/horizontal": 0.6,
        "arms/biceps": 0.25,
        "shoulders/rear": 0.15,
    },
    equipment={"low_row_machine"},
    kcal_per_kg_rep=0.049,  # ROM ~0.4 m
):
    """Event representing low row machine exercise."""


@dataclass
class IsoLateralRowEvent(
    ExerciseEvent,
    command="iso_lateral_row",
    muscle_groups={
        "back/horizontal": 0.6,
        "arms/biceps": 0.2,
        "shoulders/rear": 0.2,
    },
    equipment={"iso_lateral_row_machine"},
    kcal_per_kg_rep=0.049,  # ROM ~0.4 m
):
    """Event representing iso-lateral row machine exercise."""


@dataclass
class PecFlyEvent(
    ExerciseEvent,
    command="pec_fly",
    muscle_groups={"chest/mid": 1.0},
    equipment={"pec_fly_machine"},
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m arc
):
    """Event representing pec fly machine exercise."""


@dataclass
class DumbbellRowsEvent(
    ExerciseEvent,
    command="dumbbell_rows",
    muscle_groups={
        "back/horizontal": 0.6,
        "arms/biceps": 0.25,
        "shoulders/rear": 0.15,
    },
    equipment={"dumbbell", "bench"},
    kcal_per_kg_rep=0.049,  # ROM ~0.4 m
):
    """Event representing dumbbell rows."""


@dataclass
class InclineDumbbellPressEvent(
    ExerciseEvent,
    command="incline_dumbbell_press",
    muscle_groups={"chest/upper": 0.7, "arms/triceps": 0.3},
    equipment={"dumbbell", "incline_bench"},
    kcal_per_kg_rep=0.055,  # ROM ~0.45 m
):
    """Event representing incline dumbbell press exercise."""


@dataclass
class FacePullsEvent(
    ExerciseEvent,
    command="face_pulls",
    muscle_groups={
        "shoulders/rear": 0.5,
        "back/horizontal": 0.3,
        "shoulders/side": 0.2,
    },
    equipment={"cable_machine"},
    kcal_per_kg_rep=0.049,  # ROM ~0.4 m
):
    """Event representing face pulls exercise."""


@dataclass
class ReverseFlyesEvent(
    ExerciseEvent,
    command="reverse_flyes",
    muscle_groups={"shoulders/rear": 0.6, "back/horizontal": 0.4},
    equipment={"dumbbell"},
    limbs=2,
    kcal_per_kg_rep=0.084,  # ROM ~0.55 m arc, 20% efficiency (isolation)
):
    """Event representing reverse flyes (bent-over dumbbell rear delt fly)."""

    bodyweight_fraction: ClassVar[float | None] = 0.05


@dataclass
class HipAdductionMachineEvent(
    ExerciseEvent,
    command="hip_adduction_machine",
    muscle_groups={"legs/adductors": 1.0},
    equipment={"hip_adductor_machine"},
    kcal_per_kg_rep=0.037,  # ROM ~0.3 m
):
    """Event representing hip adduction on a machine."""


@dataclass
class HipAbductionMachineEvent(
    ExerciseEvent,
    command="hip_abduction_machine",
    muscle_groups={"legs/glutes": 1.0},
    equipment={"hip_abductor_machine"},
    kcal_per_kg_rep=0.037,  # ROM ~0.3 m
):
    """Event representing hip abduction on a machine."""


@dataclass
class SideLyingHipAdductionEvent(
    ExerciseEvent,
    command="side_lying_hip_adduction",
    muscle_groups={"legs/adductors": 1.0},
    kcal_per_kg_rep=0.025,  # Leg center of mass rises ~0.2 m.
):
    """Event representing side-lying hip adduction on the floor.

    Lying on the side, the bottom leg is lifted up.
    """

    bodyweight_fraction: ClassVar[float | None] = 0.17


@dataclass
class SideLyingHipAbductionEvent(
    ExerciseEvent,
    command="side_lying_hip_abduction",
    muscle_groups={"legs/glutes": 1.0},
    kcal_per_kg_rep=0.025,  # Leg center of mass rises ~0.2 m.
):
    """Event representing side-lying hip abduction (leg raise) on the floor.

    Lying on the side, the top leg is lifted up. Targets gluteus medius.
    """

    bodyweight_fraction: ClassVar[float | None] = 0.17


@dataclass
class GluteBridgeEvent(
    ExerciseEvent,
    command="glute_bridge",
    muscle_groups={
        "legs/glutes": 0.6,
        "legs/hamstrings": 0.25,
        "core/extension": 0.15,
    },
    kcal_per_kg_rep=0.031,  # ROM ~0.25 m
):
    """Event representing glute bridge (hip raise lying on the back)."""

    bodyweight_fraction: ClassVar[float | None] = 0.6


@dataclass
class PallofPressEvent(
    ExerciseEvent,
    command="pallof_press",
    muscle_groups={
        "core/obliques": 0.5,
        "core/stabilizers": 0.35,
        "core/abs": 0.15,
    },
    equipment={"cable_machine"},
    kcal_per_rep=0.05,
):
    """Event representing Pallof press (anti-rotation cable press)."""


@dataclass
class ProneTRaiseEvent(
    ExerciseEvent,
    command="prone_t_raise",
    muscle_groups={"back/horizontal": 0.5, "shoulders/rear": 0.5},
    kcal_per_rep=0.03,
):
    """Event representing prone T raise (arms raised sideways lying face down).

    Works the middle trapezius, rhomboids, and rear deltoids.
    """


@dataclass
class ProneYRaiseEvent(
    ExerciseEvent,
    command="prone_y_raise",
    muscle_groups={
        "back/horizontal": 0.5,
        "shoulders/rear": 0.3,
        "shoulders/side": 0.2,
    },
    kcal_per_rep=0.03,
):
    """Event representing prone Y raise (arms raised in a Y lying face down).

    Works the lower trapezius, rear and side deltoids.
    """


@dataclass
class AbWheelRolloutEvent(
    ExerciseEvent,
    command="ab_wheel_rollout",
    muscle_groups={
        "core/abs": 0.6,
        "core/stabilizers": 0.25,
        "back/vertical": 0.15,
    },
    equipment={"ab_wheel"},
    kcal_per_rep=0.15,
):
    """Event representing ab wheel rollouts."""


@dataclass
class AssistedPullUpEvent(
    ExerciseEvent,
    command="assisted_pull_up",
    muscle_groups={"back/vertical": 0.7, "arms/biceps": 0.3},
    equipment={"assisted_pull_up_machine"},
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m
):
    """Event representing assisted pull-ups on a counterweight machine.

    Weights are the effective load: body weight minus the assistance.
    """


@dataclass
class BarbellBackSquatEvent(
    ExerciseEvent,
    command="barbell_back_squat",
    muscle_groups={
        "legs/quads": 0.4,
        "legs/glutes": 0.3,
        "legs/adductors": 0.15,
        "core/extension": 0.15,
    },
    equipment={"barbell", "squat_rack"},
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m
):
    """Event representing barbell back squats."""

    bodyweight_fraction: ClassVar[float | None] = 0.75


@dataclass
class BarbellBentOverRowEvent(
    ExerciseEvent,
    command="barbell_bent_over_row",
    muscle_groups={
        "back/horizontal": 0.55,
        "arms/biceps": 0.2,
        "core/extension": 0.15,
        "shoulders/rear": 0.1,
    },
    equipment={"barbell"},
    kcal_per_kg_rep=0.049,  # ROM ~0.4 m
):
    """Event representing barbell bent-over rows."""


@dataclass
class BoxJumpsEvent(
    ExerciseEvent,
    command="box_jumps",
    muscle_groups={"legs/quads": 0.5, "legs/glutes": 0.3, "calves": 0.2},
    equipment={"box"},
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m
):
    """Event representing box jumps."""

    bodyweight_fraction: ClassVar[float | None] = 1.0


@dataclass
class CableLateralRaiseEvent(
    ExerciseEvent,
    command="cable_lateral_raise",
    muscle_groups={"shoulders/side": 1.0},
    equipment={"cable_machine"},
    kcal_per_kg_rep=0.084,  # ROM ~0.55 m arc, 20% efficiency (isolation)
):
    """Event representing one-arm cable lateral raises."""


@dataclass
class CablePullThroughEvent(
    ExerciseEvent,
    command="cable_pull_through",
    muscle_groups={
        "legs/glutes": 0.6,
        "legs/hamstrings": 0.3,
        "core/extension": 0.1,
    },
    equipment={"cable_machine"},
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m
):
    """Event representing cable pull-throughs."""


@dataclass
class CableWoodchopperEvent(
    ExerciseEvent,
    command="cable_woodchopper",
    muscle_groups={
        "core/obliques": 0.6,
        "core/abs": 0.2,
        "core/stabilizers": 0.2,
    },
    equipment={"cable_machine"},
    kcal_per_kg_rep=0.074,  # ROM ~0.6 m arc
):
    """Event representing cable woodchoppers."""


@dataclass
class CheatCurlEvent(
    ExerciseEvent,
    command="cheat_curl",
    muscle_groups={
        "arms/biceps": 0.8,
        "core/extension": 0.1,
        "shoulders/front": 0.1,
    },
    equipment={"barbell"},
    kcal_per_kg_rep=0.043,  # ROM ~0.35 m
):
    """Event representing cheat curls (barbell curls using body swing)."""


@dataclass
class ChestSupportedRowEvent(
    ExerciseEvent,
    command="chest_supported_row",
    muscle_groups={
        "back/horizontal": 0.6,
        "arms/biceps": 0.25,
        "shoulders/rear": 0.15,
    },
    equipment={"dumbbell", "incline_bench"},
    limbs=2,
    kcal_per_kg_rep=0.049,  # ROM ~0.4 m
):
    """Event representing chest-supported dumbbell rows on an incline bench."""


@dataclass
class DeadliftEvent(
    ExerciseEvent,
    command="deadlift",
    muscle_groups={
        "legs/glutes": 0.3,
        "legs/hamstrings": 0.25,
        "core/extension": 0.25,
        "legs/quads": 0.1,
        "back/horizontal": 0.1,
    },
    equipment={"barbell"},
    kcal_per_kg_rep=0.067,  # ROM ~0.55 m
):
    """Event representing barbell deadlifts."""


@dataclass
class FarmersCarryEvent(
    ExerciseEvent,
    command="farmers_carry",
    muscle_groups={
        "arms/forearms": 0.4,
        "core/stabilizers": 0.35,
        "back/horizontal": 0.15,
        "legs/quads": 0.1,
    },
    equipment={"dumbbell"},
    limbs=2,
    kcal_per_rep=0.12,  # Per second of carry.
):
    """Event representing farmer's carry.

    Sets are carry durations in seconds, weights are per hand.
    """


@dataclass
class GoodMorningsEvent(
    ExerciseEvent,
    command="good_mornings",
    muscle_groups={
        "legs/hamstrings": 0.45,
        "core/extension": 0.35,
        "legs/glutes": 0.2,
    },
    equipment={"barbell"},
    kcal_per_kg_rep=0.049,  # ROM ~0.4 m
):
    """Event representing barbell good mornings."""


@dataclass
class HipThrustEvent(
    ExerciseEvent,
    command="hip_thrust",
    muscle_groups={
        "legs/glutes": 0.7,
        "legs/hamstrings": 0.2,
        "core/extension": 0.1,
    },
    equipment={"barbell", "bench"},
    kcal_per_kg_rep=0.037,  # ROM ~0.3 m
):
    """Event representing barbell hip thrusts with the back on a bench."""

    bodyweight_fraction: ClassVar[float | None] = 0.6


@dataclass
class InclineBarbellPressEvent(
    ExerciseEvent,
    command="incline_barbell_press",
    muscle_groups={
        "chest/upper": 0.65,
        "arms/triceps": 0.2,
        "shoulders/front": 0.15,
    },
    equipment={"barbell", "incline_bench"},
    kcal_per_kg_rep=0.055,  # ROM ~0.45 m
):
    """Event representing incline barbell bench press."""


@dataclass
class InclinePushUpsEvent(
    ExerciseEvent,
    command="incline_push_ups",
    muscle_groups={
        "chest/mid": 0.65,
        "arms/triceps": 0.25,
        "shoulders/front": 0.1,
    },
    equipment={"bench"},
    kcal_per_kg_rep=0.043,  # ROM ~0.35 m
):
    """Event representing incline push ups with hands on a bench."""

    bodyweight_fraction: ClassVar[float | None] = 0.55


@dataclass
class JumpRopeEvent(
    ExerciseEvent,
    command="jump_rope",
    muscle_groups={
        "calves": 0.5,
        "legs/quads": 0.25,
        "arms/forearms": 0.15,
        "shoulders/front": 0.1,
    },
    equipment={"jump_rope"},
    kcal_per_rep=0.1,  # Per jump.
):
    """Event representing jumping rope.

    Sets are numbers of jumps.
    """


@dataclass
class KippingPullUpsEvent(
    ExerciseEvent,
    command="kipping_pull_ups",
    muscle_groups={
        "back/vertical": 0.5,
        "arms/biceps": 0.2,
        "core/abs": 0.2,
        "shoulders/front": 0.1,
    },
    equipment={"pull_up_bar"},
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m
):
    """Event representing kipping pull-ups (using body swing)."""

    bodyweight_fraction: ClassVar[float | None] = 0.75


@dataclass
class PreacherCurlEvent(
    ExerciseEvent,
    command="preacher_curl",
    muscle_groups={"arms/biceps": 1.0},
    equipment={"preacher_bench"},
    kcal_per_kg_rep=0.043,  # ROM ~0.35 m
):
    """Event representing preacher curls."""


@dataclass
class RomanianDeadliftEvent(
    ExerciseEvent,
    command="romanian_deadlift",
    muscle_groups={
        "legs/hamstrings": 0.5,
        "legs/glutes": 0.3,
        "core/extension": 0.2,
    },
    equipment={"barbell"},
    kcal_per_kg_rep=0.055,  # ROM ~0.45 m
):
    """Event representing Romanian deadlifts."""


@dataclass
class RowingMachineEvent(MoveEvent):
    """Event representing rowing on a rowing machine (ergometer)."""

    muscle_groups: ClassVar[dict[str, float]] = {
        "back/horizontal": 0.3,
        "legs/quads": 0.3,
        "legs/glutes": 0.15,
        "core/abs": 0.15,
        "arms/biceps": 0.1,
    }
    equipment: ClassVar[frozenset[str]] = frozenset({"rowing_machine"})
    arguments: ClassVar[Arguments] = MoveEvent.arguments.replace(
        ["rowing_machine"], "rowing_machine"
    )


@dataclass
class SeatedDumbbellCurlEvent(
    ExerciseEvent,
    command="seated_dumbbell_curl",
    muscle_groups={"arms/biceps": 1.0},
    equipment={"dumbbell", "bench"},
    kcal_per_kg_rep=0.043,  # ROM ~0.35 m
):
    """Event representing seated dumbbell curls."""


@dataclass
class StabilityBallStirThePotEvent(
    ExerciseEvent,
    command="stability_ball_stir_the_pot",
    muscle_groups={
        "core/abs": 0.5,
        "core/stabilizers": 0.35,
        "core/obliques": 0.15,
    },
    equipment={"stability_ball"},
    kcal_per_rep=0.05,  # Per circle.
):
    """Event representing stir the pot (forearm plank on a stability ball).

    Sets are numbers of circles.
    """


@dataclass
class StandingBarbellOverheadTricepExtensionEvent(
    ExerciseEvent,
    command="standing_barbell_overhead_tricep_extension",
    muscle_groups={"arms/triceps": 1.0},
    equipment={"barbell"},
    kcal_per_kg_rep=0.043,  # ROM ~0.35 m
):
    """Event representing standing barbell overhead tricep extensions."""


@dataclass
class TricepsPushdownEvent(
    ExerciseEvent,
    command="triceps_pushdown",
    muscle_groups={"arms/triceps": 1.0},
    equipment={"cable_machine"},
    kcal_per_kg_rep=0.037,  # ROM ~0.3 m
):
    """Event representing cable triceps pushdowns."""


@dataclass
class WideGripPulldownEvent(
    ExerciseEvent,
    command="wide_grip_pulldown",
    muscle_groups={
        "back/vertical": 0.75,
        "arms/biceps": 0.15,
        "shoulders/rear": 0.1,
    },
    equipment={"lat_machine"},
    kcal_per_kg_rep=0.061,  # ROM ~0.5 m
):
    """Event representing wide-grip lat pulldowns."""


# Exercises from old records. Some of them are not precisely defined, so they
# have no muscle groups and energy estimations.


@dataclass
class DumbbellBendEvent(ExerciseEvent, command="dumbbell_bend"):
    """Event representing an unspecified dumbbell bending exercise."""


@dataclass
class DumbbellUpEvent(ExerciseEvent, command="dumbbell_up"):
    """Event representing an unspecified dumbbell lifting exercise."""


@dataclass
class LungesEvent(
    ExerciseEvent,
    command="lunges",
    muscle_groups={
        "legs/quads": 0.45,
        "legs/glutes": 0.4,
        "legs/adductors": 0.15,
    },
):
    """Event representing lunges."""


@dataclass
class MountainClimbersEvent(
    ExerciseEvent,
    command="mountain_climbers",
    muscle_groups={"core/abs": 0.5, "legs/quads": 0.3, "shoulders/front": 0.2},
):
    """Event representing mountain climbers."""


@dataclass
class StarJumpsEvent(
    ExerciseEvent,
    command="star_jumps",
    muscle_groups={"legs/quads": 0.4, "calves": 0.3, "legs/glutes": 0.3},
):
    """Event representing star jumps."""
