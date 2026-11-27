"""Common events."""

import html
import logging
import re
from collections.abc import Collection
from dataclasses import dataclass
from typing import ClassVar, override

from chronicle.argument import Argument, Arguments
from chronicle.errors import ChronicleValueError
from chronicle.event.core import Event
from chronicle.objects.core import (
    Device,
    Dish,
    Drink,
    Food,
    Objects,
    Person,
    Place,
    Project,
    Service,
)
from chronicle.summary.core import Summary
from chronicle.time import Timedelta
from chronicle.util import unwrap_language
from chronicle.value import (
    AddedSugar,
    Alcohol,
    Calcium,
    Carbohydrates,
    Cost,
    DairySaturatedFat,
    Distance,
    Fat,
    Fiber,
    Float,
    Iron,
    Language,
    Liquid,
    Magnesium,
    Mass,
    Omega3,
    Potassium,
    ProgrammingLanguage,
    Protein,
    SaturatedFat,
    Sodium,
    Subject,
    Sugar,
    Tags,
    VitaminB12,
    VitaminC,
    VitaminD,
    Volume,
    Zinc,
)

__author__ = "Sergey Vartanov"
__email__ = "me@enzet.ru"

logger: logging.Logger = logging.getLogger(__name__)

PARAMETERS = (
    "added_sugar",
    "alcohol",
    "calcium",
    "carbohydrates",
    "dairy_saturated_fat",
    "energy",
    "fat",
    "fiber",
    "iron",
    "liquid",
    "magnesium",
    "omega3",
    "potassium",
    "protein",
    "saturated_fat",
    "sodium",
    "sugar",
    "vitamin_b12",
    "vitamin_c",
    "vitamin_d",
    "zinc",
)


@dataclass
class DoEvent(Event):
    """Event representing doing a general activity."""

    description: str | None = None
    """Description of what was done."""

    place: Place | None = None
    """Venue where the activity took place."""

    duration: Timedelta | None = None
    """Time spent on the activity."""

    arguments: ClassVar[Arguments] = (
        Arguments(["do"], "do")
        .add(Argument("description"))
        .add_class_argument("duration", Timedelta)
        .add_class_argument("tags", Tags)
        .add_object_argument("place", Place)
    )


@dataclass
class MedicationEvent(Event):
    """Event representing taking medication."""

    medication: str | None = None
    """Name of the medication taken."""

    value: float | None = None
    """Amount of the medication taken."""

    arguments: ClassVar[Arguments] = (
        Arguments(["medication"], "medication")
        .add(Argument("medication"))
        .add_class_argument("value", Float)
        .add_class_argument("tags", Tags)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        """Register the medication and its microelements."""
        if not is_main:
            return

        if self.medication:
            medication_id: str = self.medication.strip().lstrip("@").lower()
            if medication_id:
                summary.medicated.add(medication_id)

        if self.value is None:
            return

        value: float = self.value * ratio

        match self.medication:
            case "d3":
                summary.register_vitamin_d(value)
            case "c":
                summary.register_vitamin_c(value)
            case "mg":
                summary.register_magnesium(value)
            case "zn":
                summary.register_zinc(value)
            case "ca":
                summary.register_calcium(value)
            case "fe":
                summary.register_iron(value)
            case "k":
                summary.register_potassium(value)
            case "na":
                summary.register_sodium(value)
            case "b12":
                summary.register_vitamin_b12(value)
            case "omega3":
                # Medication value is in milligrams, summary expects grams.
                summary.register_omega3(value / 1000.0)


@dataclass
class AppointmentEvent(Event):
    """Event representing an appointment or meeting."""

    description: str | None = None
    """Description of the appointment."""

    arguments: ClassVar[Arguments] = (
        Arguments(["appointment"], "appointment")
        .add(Argument("description"))
        .add_class_argument("tags", Tags)
    )


@dataclass
class CookEvent(Event):
    """Event representing cooking food."""

    food: Food | None = None
    """Dish or drink that was cooked."""

    arguments: ClassVar[Arguments] = (
        Arguments(["cook"], "cook")
        .add_object_argument("food", Food, is_main=True, inline_class=Dish)
        .add_class_argument("tags", Tags)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        """Register unique dish."""
        if is_main and self.food:
            summary.register_dish(self.food.title or self.food.id)


@dataclass
class CleanEvent(Event):
    """Event representing cleaning something."""

    object_: str | None = None
    """Object that was cleaned (raw string, may be comma-separated)."""

    arguments: ClassVar[Arguments] = (
        Arguments(["clean", "wash"], "clean")
        .add(Argument("object_"), is_main=True)
        .add_class_argument("tags", Tags)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        if is_main and self.object_:
            for part in self.object_.split(","):
                stripped = part.strip().lstrip("@")
                if stripped:
                    summary.cleaned.add(stripped)


@dataclass
class CutEvent(Event):
    """Event representing cutting something."""

    object_: str | None = None
    """Object that was cut."""

    arguments: ClassVar[Arguments] = (
        Arguments(["cut"], "cut")
        .add(Argument("object_"))
        .add_class_argument("tags", Tags)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        if is_main and self.object_:
            for part in self.object_.split(","):
                stripped = part.strip().lstrip("@")
                if stripped:
                    summary.cut.add(stripped)


@dataclass
class EatEvent(Event):
    """Event representing eating food."""

    dish: Dish | None = None
    """Reference to a predefined dish object."""

    multiplier: float | None = None
    """Scaling factor applied to dish nutrition (e.g. `x2`)."""

    energy: float | None = None
    """Energy in kilocalories."""

    carbohydrates: Carbohydrates | None = None
    """Carbohydrates in grams."""

    protein: Protein | None = None
    """Protein in grams."""

    fat: Fat | None = None
    """Fat in grams."""

    saturated_fat: SaturatedFat | None = None
    """Saturated fat in grams."""

    dairy_saturated_fat: DairySaturatedFat | None = None
    """Dairy saturated fat in grams."""

    fiber: Fiber | None = None
    """Dietary fiber in grams."""

    sugar: Sugar | None = None
    """Total sugar in grams."""

    added_sugar: AddedSugar | None = None
    """Added sugar in grams."""

    omega3: Omega3 | None = None
    """Omega-3 fatty acids in grams."""

    calcium: Calcium | None = None
    """Calcium in milligrams."""

    iron: Iron | None = None
    """Iron in milligrams."""

    vitamin_d: VitaminD | None = None
    """Vitamin D in international units."""

    magnesium: Magnesium | None = None
    """Magnesium in milligrams."""

    zinc: Zinc | None = None
    """Zinc in milligrams."""

    potassium: Potassium | None = None
    """Potassium in milligrams."""

    sodium: Sodium | None = None
    """Sodium in milligrams."""

    vitamin_c: VitaminC | None = None
    """Vitamin C in milligrams."""

    vitamin_b12: VitaminB12 | None = None
    """Vitamin B12 in micrograms."""

    alcohol: Alcohol | None = None
    """Pure alcohol (ethanol) in grams."""

    liquid: Liquid | None = None
    """Liquid volume in milliliters."""

    arguments: ClassVar[Arguments] = (
        Arguments(["eat"], "eat")
        .add_object_argument("dish", Dish)
        .add(
            Argument(
                "multiplier",
                patterns=[re.compile(r"x(\d+(?:\.\d+)?)")],
                extractors=[lambda x: float(x(1))],
                command_printer=lambda x: f"x{x}",
            )
        )
        .add(
            Argument(
                "energy",
                patterns=[re.compile(r"(\d+(?:\.\d+)?)kcal")],
                extractors=[lambda x: float(x(1))],
                command_printer=lambda x: f"{x}kcal",
            )
        )
        .add_class_argument("carbohydrates", Carbohydrates)
        .add_class_argument("protein", Protein)
        .add_class_argument("fat", Fat)
        .add_class_argument("saturated_fat", SaturatedFat)
        .add_class_argument("dairy_saturated_fat", DairySaturatedFat)
        .add_class_argument("fiber", Fiber)
        .add_class_argument("sugar", Sugar)
        .add_class_argument("added_sugar", AddedSugar)
        .add_class_argument("omega3", Omega3)
        .add_class_argument("calcium", Calcium)
        .add_class_argument("iron", Iron)
        .add_class_argument("vitamin_d", VitaminD)
        .add_class_argument("magnesium", Magnesium)
        .add_class_argument("zinc", Zinc)
        .add_class_argument("potassium", Potassium)
        .add_class_argument("sodium", Sodium)
        .add_class_argument("vitamin_c", VitaminC)
        .add_class_argument("vitamin_b12", VitaminB12)
        .add_class_argument("alcohol", Alcohol)
        .add_class_argument("liquid", Liquid)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        multiplier = self.multiplier if self.multiplier is not None else 1.0
        scale = multiplier * ratio

        for key in PARAMETERS:
            value = None
            if self_value := getattr(self, key):
                value = self_value
            elif self.dish and (object_value := getattr(self.dish, key)):
                value = object_value
            if value is not None:
                register = getattr(summary, "register_" + key)
                if isinstance(value, float):
                    register(value * scale)
                else:
                    register(value.value * scale)


@dataclass
class LearnEvent(Event):
    """Event representing learning or studying something."""

    subject: Subject | None = None
    """Subject being learned."""

    service: Service | None = None
    """Method of learning: Duolingo, Memrise, etc."""

    actions: float | None = None
    """Number of actions or score."""

    duration: Timedelta | None = None
    """Duration of the learning event."""

    arguments: ClassVar[Arguments] = (
        Arguments(["learn"], "learn")
        .add_class_argument("subject", Subject)
        .add_object_argument("service", Service)
        .add_class_argument("duration", Timedelta)
        .add(
            Argument(
                "actions",
                prefix="actions:",
                loader=lambda value, _: float(value),
                command_printer=lambda x: f"actions: {x:g}",
            )
        )
        .add_class_argument("tags", Tags)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        message: str

        if not self.subject:
            # Old records may lack the subject, there is nothing to register.
            return

        if not isinstance(self.subject, Subject):
            message = f"Event {self} has invalid subject."
            raise ChronicleValueError(message, self)

        if duration := self.get_duration():
            summary.register_learn(duration * ratio, self.subject, self.service)


@dataclass
class WriteEvent(Event):
    """Event representing writing something."""

    title: str | None = None
    """Title of the document was written."""

    language: Language | None = None
    """Language used for writing."""

    duration: Timedelta | None = None
    """Duration of the writing event."""

    volume: Volume | None = None
    """Volume of the writing event."""

    person: Person | None = None
    """Person you were writing to."""

    service: Service | None = None
    """Service used to write the document."""

    arguments: ClassVar[Arguments] = (
        Event.arguments.replace(["write"], "write")
        .add(Argument("title"), is_main=True)
        .add_class_argument("language", Language)
        .add_class_argument("duration", Timedelta)
        .add_class_argument("volume", Volume)
        .add_object_argument("person", Person)
        .add_object_argument("service", Service)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        if not self.language:
            return

        if not self.get_duration() and self.volume:
            if self.volume.measure == "words" and self.volume.value:
                summary.register_write_words(
                    self.volume.value * ratio, self.language, self.service
                )
        elif duration := self.get_duration():
            summary.register_write(
                duration * ratio, self.language, self.service
            )

    @override
    def to_html(self, objects: Objects, exclude: Collection[str] = ()) -> str:
        """Get HTML representation of an event.

        :param exclude: keys of arguments not to show, e.g. `tags`
        """
        text: str = "write"

        for argument in self.arguments.arguments:
            if argument.key in exclude:
                continue
            if argument.key == "person" and self.service and self.person:
                name: str | None = unwrap_language(self.person.name)
                link: str | None = (
                    self.person.get_social_link(self.service.name)
                    if self.service.name
                    else None
                )
                if link:
                    text += f' to <a href="{html.escape(link)}">{name}</a>'
                    continue
            if hasattr(self, argument.key) and getattr(self, argument.key):
                string: str = argument.html_printer(
                    objects, getattr(self, argument.key)
                )
                if string:
                    text += " " + string
        return text


@dataclass
class BedEvent(Event):
    """Event representing going to bed."""

    arguments: ClassVar[Arguments] = Arguments(["bed"], "bed")


@dataclass
class BuyEvent(Event):
    """Event representing purchasing something."""

    object_: str | None = None
    """Item that was purchased."""

    for_: str | None = None
    """Who the item was purchased for."""

    cost: Cost | None = None
    """Cost of the purchase."""

    # The same item may be bought several times in one purchase.
    check_duplicates: ClassVar[bool] = False

    arguments: ClassVar[Arguments] = (
        Arguments(["buy"], "buy")
        .add(Argument("object_"))
        .add(Argument("for_", prefix="for"))
        .add_class_argument("cost", Cost)
    )


@dataclass
class PlayEvent(Event):
    """Event representing playing a game."""

    game: str | None = None
    """Name of the game played."""

    arguments: ClassVar[Arguments] = Arguments(["play"], "play").add(
        Argument("game")
    )


@dataclass
class ChessEvent(Event):
    """Event representing playing chess."""

    service: Service | None = None
    """Service used to play, e.g. Duolingo."""

    arguments: ClassVar[Arguments] = Arguments(
        ["chess"], "chess"
    ).add_object_argument("service", Service, prefix="using")


@dataclass
class SpeakEvent(Event):
    """Event representing speaking in a language."""

    language: Language | None = None
    """Language that was spoken."""

    duration: Timedelta | None = None
    """Duration of the speaking event."""

    place: Place | None = None
    """Place where the speaking happened, e.g. a language club."""

    service: Service | None = None
    """Service used to speak, e.g. ChatGPT."""

    person: Person | None = None
    """Person you were speaking with."""

    arguments: ClassVar[Arguments] = (
        Arguments(["speak"], "speak")
        .add_class_argument("language", Language)
        .add_class_argument("duration", Timedelta)
        .add_object_argument("place", Place)
        .add_object_argument("service", Service)
        .add_object_argument("person", Person)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        if self.language and (duration := self.get_duration()):
            summary.register_speak(duration * ratio, self.language)


@dataclass
class CallEvent(Event):
    """Event representing making a call."""

    with_: str | None = None
    """Person called."""

    video: str | None = None
    """Type of video call: either `camera` or `screen`."""

    service: Service | None = None
    """Service used for the call, e.g. Telegram."""

    arguments: ClassVar[Arguments] = (
        Arguments(["call"], "call")
        .add(Argument("with_", prefix="to"))
        .add(Argument("video", patterns=[re.compile(r"(camera|screen)")]))
        .add_object_argument("service", Service)
    )


@dataclass
class SitEvent(Event):
    """Event representing sitting."""

    arguments: ClassVar[Arguments] = Arguments(["sit"], "sit")


@dataclass
class TryEvent(Event):
    """Event representing trying clothes on."""

    item: str | None = None
    """Item that was tried on."""

    arguments: ClassVar[Arguments] = Arguments(["try"], "try").add(
        Argument("item")
    )


@dataclass
class ReviewEvent(Event):
    """Event representing reviewing a project."""

    project: str | None = None
    """Project being reviewed."""

    language: Language | None = None
    """Language of the reviewed text."""

    arguments: ClassVar[Arguments] = (
        Arguments(["review"], "review")
        .add(Argument("project"))
        .add_class_argument("language", Language)
    )


@dataclass
class IronEvent(Event):
    """Event representing ironing clothes."""

    arguments: ClassVar[Arguments] = Arguments(["iron"], "iron")


@dataclass
class ResearchEvent(Event):
    """Event representing doing research."""

    description: str | None = None
    """Description of what was researched."""

    duration: Timedelta | None = None
    """Duration of the research event."""

    arguments: ClassVar[Arguments] = (
        Arguments(["research"], "research")
        .add(Argument("description"), is_main=True)
        .add_class_argument("duration", Timedelta)
        .add_class_argument("tags", Tags)
    )


@dataclass
class VoteEvent(Event):
    """Event representing voting."""

    arguments: ClassVar[Arguments] = Arguments(["vote"], "vote")


@dataclass
class SiteDefectsEvent(Event):
    """Event representing finding site defects."""

    arguments: ClassVar[Arguments] = Arguments(["site_defects"], "site_defects")


@dataclass
class VomitEvent(Event):
    """Event representing vomiting."""

    arguments: ClassVar[Arguments] = Arguments(["vomit"], "vomit")


@dataclass
class PainEvent(Event):
    """Event representing experiencing pain."""

    arguments: ClassVar[Arguments] = Arguments(["pain"], "pain")


@dataclass
class ShaveEvent(Event):
    """Event representing shaving."""

    object_: str | None = None
    """What was shaved."""

    arguments: ClassVar[Arguments] = (
        Arguments(["shave"], "shave")
        .add(Argument("object_"))
        .add_class_argument("tags", Tags)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        if is_main and self.object_:
            for part in self.object_.split(","):
                stripped = part.strip().lstrip("@")
                if stripped:
                    summary.shaved.add(stripped)


@dataclass
class DrinkEvent(Event):
    """Event representing drinking something."""

    drink: Drink | None = None
    """Reference to a predefined drink object."""

    multiplier: float | None = None
    """Scaling factor applied to drink nutrition."""

    liquid: float | None = None
    """Amount of the liquid."""

    energy: float | None = None
    """Energy in kilocalories."""

    carbohydrates: Carbohydrates | None = None
    """Carbohydrates in grams."""

    protein: Protein | None = None
    """Protein in grams."""

    fat: Fat | None = None
    """Fat in grams."""

    saturated_fat: SaturatedFat | None = None
    """Saturated fat in grams."""

    dairy_saturated_fat: DairySaturatedFat | None = None
    """Dairy saturated fat in grams."""

    fiber: Fiber | None = None
    """Dietary fiber in grams."""

    sugar: Sugar | None = None
    """Total sugar in grams."""

    added_sugar: AddedSugar | None = None
    """Added sugar in grams."""

    omega3: Omega3 | None = None
    """Omega-3 fatty acids in grams."""

    calcium: Calcium | None = None
    """Calcium in milligrams."""

    iron: Iron | None = None
    """Iron in milligrams."""

    vitamin_d: VitaminD | None = None
    """Vitamin D in international units."""

    magnesium: Magnesium | None = None
    """Magnesium in milligrams."""

    zinc: Zinc | None = None
    """Zinc in milligrams."""

    potassium: Potassium | None = None
    """Potassium in milligrams."""

    sodium: Sodium | None = None
    """Sodium in milligrams."""

    vitamin_c: VitaminC | None = None
    """Vitamin C in milligrams."""

    vitamin_b12: VitaminB12 | None = None
    """Vitamin B12 in micrograms."""

    alcohol: Alcohol | None = None
    """Pure alcohol (ethanol) in grams."""

    arguments: ClassVar[Arguments] = (
        Arguments(["drink"], "drink")
        .add_object_argument("drink", Drink)
        .add(
            Argument(
                "multiplier",
                patterns=[re.compile(r"x(\d+(?:\.\d+)?)")],
                extractors=[lambda x: float(x(1))],
                command_printer=lambda x: f"x{x}",
            )
        )
        .add(
            Argument(
                "liquid",
                patterns=[re.compile(r"(\d+(?:\.\d+)?)ml")],
                extractors=[lambda x: float(x(1))],
                command_printer=lambda x: f"{x}ml",
            )
        )
        .add(
            Argument(
                "energy",
                patterns=[re.compile(r"(\d+(?:\.\d+)?)kcal")],
                extractors=[lambda x: float(x(1))],
                command_printer=lambda x: f"{x}kcal",
            )
        )
        .add_class_argument("carbohydrates", Carbohydrates)
        .add_class_argument("protein", Protein)
        .add_class_argument("fat", Fat)
        .add_class_argument("saturated_fat", SaturatedFat)
        .add_class_argument("dairy_saturated_fat", DairySaturatedFat)
        .add_class_argument("fiber", Fiber)
        .add_class_argument("sugar", Sugar)
        .add_class_argument("added_sugar", AddedSugar)
        .add_class_argument("omega3", Omega3)
        .add_class_argument("calcium", Calcium)
        .add_class_argument("iron", Iron)
        .add_class_argument("vitamin_d", VitaminD)
        .add_class_argument("magnesium", Magnesium)
        .add_class_argument("zinc", Zinc)
        .add_class_argument("potassium", Potassium)
        .add_class_argument("sodium", Sodium)
        .add_class_argument("vitamin_c", VitaminC)
        .add_class_argument("vitamin_b12", VitaminB12)
        .add_class_argument("alcohol", Alcohol)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        multiplier = self.multiplier if self.multiplier is not None else 1.0
        scale = multiplier * ratio

        for key in PARAMETERS:
            value = (
                getattr(self.drink, key)
                if (self.drink and getattr(self.drink, key))
                else getattr(self, key)
            )
            if value is not None:
                register = getattr(summary, "register_" + key)
                if isinstance(value, float):
                    register(value * scale)
                else:
                    register(value.value * scale)


@dataclass
class PayEvent(Event):
    """Event representing making a payment."""

    goods: str | None = None
    """Description of what was paid for."""

    cost: Cost | None = None
    """Amount paid."""

    arguments: ClassVar[Arguments] = (
        Arguments(["pay"], "pay")
        .add(Argument("goods", prefix="for"))
        .add_class_argument("cost", Cost)
    )

    @override
    def get_color(self) -> str:
        return "#FF0000"


@dataclass
class ProgramEvent(Event):
    """Event representing programming.

    This event also includes everything that is related to programming,
    including reading code, reading documentation, searching information, etc.
    """

    project: Project | None = None
    """Project being worked on."""

    language: ProgrammingLanguage | None = None
    """Programming language used."""

    task: str | None = None
    """Task being worked on."""

    duration: Timedelta | None = None
    """Duration of programming session."""

    service: Service | None = None
    """Service used for programming, e.g. an AI assistant."""

    arguments: ClassVar[Arguments] = (
        Arguments(["program"], "program")
        .add_object_argument("project", Project, is_insert=True)
        .add(
            Argument(
                "task",
                patterns=[re.compile(r"#([0-9A-Za-z!#_-]+)")],
                command_printer=lambda x: f"#{x}",
            )
        )
        .add_class_argument("language", ProgrammingLanguage)
        .add_class_argument("duration", Timedelta)
        .add_object_argument("service", Service)
        .add_class_argument("tags", Tags)
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        if self.project:
            if "work" in self.project.tags and (
                duration := self.get_duration()
            ):
                summary.register_work(duration * ratio)
        else:
            logger.warning(
                "Unknown project `%s` in `%s`.", self.project, self.source
            )


class SleepEvent(Event):
    """Event representing sleeping."""

    arguments: ClassVar[Arguments] = Arguments(["sleep"], "sleep")

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, is_main: bool = True
    ) -> None:
        if duration := self.get_duration():
            summary.register_sleep(duration * ratio)

    @override
    def get_color(self) -> str:
        return "#AACCCC"


class InBedEvent(Event):
    """Event representing being in bed."""

    arguments: ClassVar[Arguments] = Arguments(["in_bed"], "in_bed")


@dataclass
class WeightEvent(Event):
    """Event representing a body weight measurement."""

    mass: Mass | None = None
    """Body mass in kilograms."""

    arguments: ClassVar[Arguments] = Arguments(
        ["weight"], "weight"
    ).add_class_argument("mass", Mass)


@dataclass
class WaistEvent(Event):
    """Event representing a waist circumference measurement."""

    circumference: Distance | None = None
    """Waist circumference in centimeters."""

    arguments: ClassVar[Arguments] = Arguments(
        ["waist"], "waist"
    ).add_class_argument("circumference", Distance)


@dataclass
class BackupEvent(Event):
    """Event representing backing up a device."""

    device: Device | None = None
    """Device being backed up."""

    arguments: ClassVar[Arguments] = Event.arguments.replace(
        ["backup"], "backup"
    ).add_object_argument("device", Device, is_main=True)


@dataclass
class CommitEvent(Event):
    """Event representing making git commits."""

    project: str | None = None
    """Git project name."""

    count: int = 1
    """Number of commits made."""

    arguments: ClassVar[Arguments] = (
        Arguments(["commit"], "commit")
        .add(Argument("project"))
        .add(Argument("count", prefix="count:"))
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        if is_main and self.project:
            summary.register_commits(self.project, int(self.count * ratio))


@dataclass
class PostEvent(Event):
    """Event representing posting in social media."""

    service: Service | None = None
    """Social media service posted to."""

    count: int = 1
    """Number of posts/replies."""

    type: str = "post"
    """Type of post: post/reply."""

    arguments: ClassVar[Arguments] = (
        Arguments(["post"], "post")
        .add_object_argument("service", Service, is_main=True)
        .add(Argument("type", patterns=[re.compile(r"(post|reply)")]))
        .add(
            Argument(
                "count",
                patterns=[re.compile(r"x(\d+)")],
                extractors=[lambda x: int(x(1))],
                command_printer=lambda x: f"x{x}",
            )
        )
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        if is_main:
            service_id = self.service.id if self.service else "unknown"
            if self.type == "post":
                summary.posts[service_id] += self.count
            elif self.type == "reply":
                summary.replies[service_id] += self.count


@dataclass
class SmokeEvent(Event):
    """Event representing smoking."""

    object_: str | None = "cigarette"
    """Type of smoked item: cigarette or cigare."""

    count: int = 1
    """Number of items smoked."""

    arguments: ClassVar[Arguments] = (
        Arguments(["smoke"], "smoke")
        .add(
            Argument(
                "object_",
                patterns=[re.compile(r"(cigarette|cigare)")],
            )
        )
        .add(
            Argument(
                "count",
                patterns=[re.compile(r"x(\d+)")],
                extractors=[lambda x: int(x(1))],
                command_printer=lambda x: f"x{x}",
            )
        )
    )

    @override
    def register_summary(
        self, summary: Summary, ratio: float = 1.0, *, is_main: bool = True
    ) -> None:
        if is_main:
            summary.register_smoking(self.count)


@dataclass
class DiscussEvent(Event):
    """Event representing discussing something with somebody."""

    subject: str | None = None
    """What was discussed."""

    with_: str | None = None
    """Who participated in the discussion."""

    arguments: ClassVar[Arguments] = (
        Arguments(["discuss"], "discuss")
        .add(Argument("subject"))
        .add(Argument("with_", prefix="with"))
        .add_class_argument("tags", Tags)
    )


@dataclass
class TemperatureEvent(Event):
    """Event representing a body temperature measurement."""

    temperature: float | None = None
    """Body temperature in degrees Celsius."""

    arguments: ClassVar[Arguments] = Arguments(
        ["temperature"], "temperature"
    ).add(
        Argument(
            "temperature",
            patterns=[re.compile(r"(\d+(?:\.\d+)?)C")],
            extractors=[lambda groups: float(groups(1))],
            command_printer=lambda x: f"{x}C",
        )
    )


@dataclass
class HeartRateEvent(Event):
    """Event representing a heart rate measurement."""

    heart_rate: float | None = None
    """Heart rate in beats per minute."""

    arguments: ClassVar[Arguments] = Arguments(
        ["heart_rate"], "heart_rate"
    ).add(
        Argument(
            "heart_rate",
            patterns=[re.compile(r"(\d+(?:\.\d+)?)bpm")],
            extractors=[lambda groups: float(groups(1))],
            command_printer=lambda x: f"{x:g}bpm",
        )
    )
